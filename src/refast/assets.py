"""Asset pipeline for Refast: manifest parsing, chunk resolution, and HTML shell rendering."""

from __future__ import annotations

import hashlib
import html
import json
import re
import stat
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from refast.app import RefastApp

# Static directory path for the built React client
STATIC_DIR = Path(__file__).parent / "static"

# MIME types that browsers may execute as active content — never serve these
# with their declared type; remap to application/octet-stream.
UNSAFE_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "text/html",
        "text/xml",
        "application/xhtml+xml",
        "application/xml",
        "application/javascript",
        "application/x-javascript",
        "text/javascript",
        "image/svg+xml",
    }
)

# All known lazy feature-chunk names (must match vite manualChunks keys)
ALL_FEATURE_CHUNKS = frozenset(
    {
        "charts",
        "markdown",
        "mermaid",
        "katex",
        "icons",
        "navigation",
        "overlay",
        "controls",
    }
)


_MAX_ASSET_CACHE_ENTRIES = 32
_manifest_cache: dict[Path, tuple[int, dict[str, Any]]] = {}
_client_css_cache: dict[Path, tuple[int, bool]] = {}
_asset_version_cache: dict[Path, tuple[int, int, str]] = {}

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_CSP_NONCE_RE = re.compile(r"^[A-Za-z0-9+/_=-]+$")
_CLOSE_STYLE_RE = re.compile(r"</(style)", re.IGNORECASE)
_CLOSE_SCRIPT_RE = re.compile(r"</(script)", re.IGNORECASE)


def _safe_json_for_script(obj: Any) -> str:
    """Serialize *obj* to JSON safe for embedding inside HTML ``<script>`` tags.

    Escapes ``<``, ``>``, ``&``, and Unicode line/paragraph separators
    (U+2028, U+2029) so embedded JSON cannot break out of ``<script>``
    elements or trigger JavaScript syntax errors.
    """
    raw = json.dumps(obj)
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _escape_inline_style(css: str) -> str:
    """Neutralize closing ``</style`` sequences inside inline ``<style>`` blocks."""
    return _CLOSE_STYLE_RE.sub(r"<\\/\1", css)


def _escape_inline_script(js: str) -> str:
    """Neutralize closing ``</script`` sequences inside inline ``<script>`` blocks."""
    return _CLOSE_SCRIPT_RE.sub(r"<\\/\1", js)


def _validate_asset_url(url: str, label: str = "URL") -> str:
    """Validate that an asset URL uses ``https://``, ``http://``, or ``/``.

    Rejects control characters, protocol-relative ``//`` URLs, and dangerous
    schemes such as ``javascript:``, ``vbscript:``, and ``data:``.
    """
    if _CONTROL_CHAR_RE.search(url):
        raise ValueError(f"Invalid {label}: contains control characters")
    stripped = url.strip()
    lower = stripped.lower()
    if lower.startswith(("https://", "http://")):
        return stripped
    if stripped.startswith("/") and not stripped.startswith("//"):
        return stripped
    raise ValueError(f"Unsafe or unsupported {label} scheme: {url!r}")


def _classify_custom_asset(entry: str) -> tuple[bool, str]:
    """Classify a ``custom_css`` / ``custom_js`` entry as a URL or inline snippet.

    Returns:
        Tuple ``(is_url, value)``. Raises ``ValueError`` if the entry
        uses an unsafe or malformed URL scheme.
    """
    stripped = entry.lstrip()
    collapsed = re.sub(r"[\x00-\x20\x7f]+", "", stripped).lower()
    if collapsed.startswith(("javascript:", "vbscript:", "data:", "file:", "blob:")):
        raise ValueError(f"Unsafe URL scheme in custom asset: {entry!r}")
    if collapsed.startswith(("http://", "https://")) or (
        stripped.startswith("/") and not stripped.startswith("//")
    ):
        return True, _validate_asset_url(entry, "custom asset URL")
    if collapsed.startswith(("http:", "https:")):
        raise ValueError(f"Malformed URL scheme in custom asset: {entry!r}")
    return False, entry


def _load_manifest(use_cache: bool = True) -> dict[str, Any]:
    """Load the Vite build manifest from static/manifest.json.

    Uses mtime-keyed caching when *use_cache* is ``True`` so repeated page
    renders avoid synchronous disk reads. Returns an empty dict if the file
    doesn't exist (pre-built assets may not include a manifest in development).
    """
    manifest_path = STATIC_DIR / "manifest.json"
    try:
        st = manifest_path.stat()
    except OSError:
        _manifest_cache.pop(manifest_path, None)
        return {}

    if not stat.S_ISREG(st.st_mode):
        return {}

    mtime_ns = st.st_mtime_ns
    if use_cache:
        cached = _manifest_cache.get(manifest_path)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]

    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if use_cache:
        if len(_manifest_cache) >= _MAX_ASSET_CACHE_ENTRIES:
            _manifest_cache.clear()
        _manifest_cache[manifest_path] = (mtime_ns, data)
    return data


def _has_client_css(use_cache: bool = True) -> bool:
    """Check whether static/refast-client.css exists, with optional mtime caching."""
    client_css_path = STATIC_DIR / "refast-client.css"
    if not use_cache:
        return client_css_path.exists()

    try:
        dir_mtime_ns = STATIC_DIR.stat().st_mtime_ns
    except OSError:
        _client_css_cache.pop(client_css_path, None)
        return False

    cached = _client_css_cache.get(client_css_path)
    if cached is not None and cached[0] == dir_mtime_ns:
        return cached[1]

    exists = client_css_path.exists()
    if len(_client_css_cache) >= _MAX_ASSET_CACHE_ENTRIES:
        _client_css_cache.clear()
    _client_css_cache[client_css_path] = (dir_mtime_ns, exists)
    return exists


def get_static_file_version(
    filename: str,
    use_cache: bool = True,
    static_dir: Path | None = None,
) -> str | None:
    """Return a short content hash for a static asset, cached by mtime and size.

    Returns ``None`` if the file does not exist or is not a regular file.
    """
    base_dir = static_dir if static_dir is not None else STATIC_DIR
    file_path = base_dir / filename
    try:
        st = file_path.stat()
    except OSError:
        _asset_version_cache.pop(file_path, None)
        return None

    if not stat.S_ISREG(st.st_mode):
        return None

    mtime_ns = st.st_mtime_ns
    size = st.st_size
    if use_cache:
        cached = _asset_version_cache.get(file_path)
        if cached is not None and cached[0] == mtime_ns and cached[1] == size:
            return cached[2]

    digest = hashlib.sha256(file_path.read_bytes()).hexdigest()[:12]
    if use_cache:
        if len(_asset_version_cache) >= _MAX_ASSET_CACHE_ENTRIES:
            _asset_version_cache.clear()
        _asset_version_cache[file_path] = (mtime_ns, size, digest)
    return digest


def _versioned_static_url(filename: str, use_cache: bool = True) -> str:
    """Build a ``/static/<filename>`` URL with a ``?v=<hash>`` query string when available."""
    version = get_static_file_version(filename, use_cache=use_cache)
    if version:
        return f"/static/{filename}?v={version}"
    return f"/static/{filename}"


def _chunk_feature(file_name: str, entry: dict[str, Any]) -> str | None:
    """Infer which feature bucket a manifest entry belongs to.

    Returns ``None`` for non-feature (shared/vendor/core) chunks.
    """
    name = entry.get("name")
    if isinstance(name, str) and name in ALL_FEATURE_CHUNKS:
        return name

    src = str(entry.get("src", ""))
    if "src/components/charts/" in src:
        return "charts"
    if src.endswith("/shadcn/navigation.tsx"):
        return "navigation"
    if src.endswith("/shadcn/overlay.tsx"):
        return "overlay"
    if src.endswith("/shadcn/controls.tsx"):
        return "controls"
    if src.endswith("/shadcn/icon.tsx"):
        return "icons"
    if "markdown" in src:
        return "markdown"

    for feature in ALL_FEATURE_CHUNKS:
        if file_name.startswith(f"refast-{feature}-"):
            return feature
    return None


def _get_chunk_files(
    manifest: dict[str, Any],
    preloaded_features: list[str] | None,
    client_mode: str = "full",
) -> list[str]:
    """Derive the list of JS chunk filenames to include from the manifest.

    Args:
        manifest: Parsed Vite manifest.json contents.
        preloaded_features: Which feature chunks should be hinted with
            ``modulepreload``. ``None`` means no feature chunks are preloaded.
        client_mode: Either "full" or "core".

    Returns:
        List of JS filenames (relative to /static/) in load order.
        The entry chunk is always first.
    """
    entry_name = "refast-client" if client_mode == "full" else "refast-client-core"
    default_entry_file = f"{entry_name}.js"

    if not manifest:
        return [default_entry_file]

    allowed = set(preloaded_features or [])

    entry_key: str | None = None
    entry_file = default_entry_file
    for key, entry in manifest.items():
        if entry.get("isEntry") is True and entry.get("name") == entry_name:
            entry_key = key
            entry_file = entry.get("file", default_entry_file)
            break

    if entry_key is None:
        return [entry_file]

    result: list[str] = []
    seen_files: set[str] = set()
    visited_keys: set[str] = set()

    def _add_file(file_name: str) -> None:
        if file_name.endswith(".js") and file_name not in seen_files:
            seen_files.add(file_name)
            result.append(file_name)

    def _walk(key: str) -> None:
        if key in visited_keys:
            return
        visited_keys.add(key)

        entry = manifest.get(key, {})
        file_name = str(entry.get("file", ""))
        if not file_name:
            return

        feature = _chunk_feature(file_name, entry)
        if feature is not None and feature not in allowed:
            return

        _add_file(file_name)
        for imported_key in entry.get("imports", []):
            if isinstance(imported_key, str):
                _walk(imported_key)

    _add_file(entry_file)
    for imported_key in manifest.get(entry_key, {}).get("imports", []):
        if isinstance(imported_key, str):
            _walk(imported_key)

    return result


def render_html_shell(app: RefastApp, csp_nonce: str | None = None) -> str:
    """Render the full HTML shell for a Refast page.

    Resolves the asset chunks from the build manifest, injects feature
    preload hints, extension loader scripts, theme overrides, and custom
    head/body tags configured on *app*.

    Args:
        app: The :class:`~refast.app.RefastApp` instance.
        csp_nonce: Optional cryptographic CSP nonce to attach to all inline
            ``<script>`` and ``<style>`` tags and emit via
            ``<meta name="csp-nonce" content="...">``.

    Returns:
        A complete ``<!DOCTYPE html>`` string ready to send as an HTTP response.
    """
    nonce_attr = ""
    csp_meta_tag = ""
    if csp_nonce is not None:
        if not _CSP_NONCE_RE.fullmatch(csp_nonce):
            raise ValueError(
                "Invalid csp_nonce: must contain only base64/base64url alphanumeric characters"
            )
        escaped_nonce = html.escape(csp_nonce, quote=True)
        nonce_attr = f' nonce="{escaped_nonce}"'
        csp_meta_tag = f'<meta name="csp-nonce" content="{escaped_nonce}">'

    use_cache = not app.debug
    has_client_css = _has_client_css(use_cache=use_cache)

    # Resolve chunk files from the build manifest
    manifest = _load_manifest(use_cache=use_cache)
    lazy_features = (
        (set(app.lazy_features) & ALL_FEATURE_CHUNKS)
        if app.lazy_features is not None
        else set(ALL_FEATURE_CHUNKS)
    )
    preloaded_features = (
        set(app.preloaded_features) & ALL_FEATURE_CHUNKS
        if app.preloaded_features is not None
        else set()
    )
    startup_features = sorted(preloaded_features | (set(ALL_FEATURE_CHUNKS) - lazy_features))
    chunk_files = _get_chunk_files(manifest, startup_features, app.client_mode)

    # Build script tags — entry is type="module", chunks are modulepreload
    client_css_url = html.escape(
        _versioned_static_url("refast-client.css", use_cache=use_cache),
        quote=True,
    )
    client_css = f'<link rel="stylesheet" href="{client_css_url}">' if has_client_css else ""

    # The entry module + feature chunks
    script_tags: list[str] = []
    preload_tags: list[str] = []
    entry_js = "refast-client.js" if app.client_mode == "full" else "refast-client-core.js"
    for f in chunk_files:
        if f == entry_js:
            safe_path = html.escape(_versioned_static_url(f, use_cache=use_cache), quote=True)
            script_tags.append(f'<script type="module" src="{safe_path}"></script>')
        else:
            safe_path = html.escape(f"/static/{f}", quote=True)
            preload_tags.append(f'<link rel="modulepreload" href="{safe_path}">')

    # Collect extension assets and metadata
    extension_styles: list[str] = []
    extension_script_map: dict[str, list[str]] = {}
    extension_component_map: dict[str, str] = {}
    for ext in app._extensions.values():
        for url in ext.get_style_urls():
            validated_url = _validate_asset_url(url, "extension style URL")
            extension_styles.append(
                f'<link rel="stylesheet" href="{html.escape(validated_url, quote=True)}">'
            )
        extension_script_map[ext.name] = [
            _validate_asset_url(url, "extension script URL") for url in ext.get_script_urls()
        ]
        for component in ext.components:
            component_type = getattr(component, "component_type", component.__name__)
            extension_component_map[component_type] = ext.name

    extension_names = set(extension_script_map.keys())
    lazy_extensions = (
        set(app.lazy_extensions) if app.lazy_extensions is not None else set(extension_names)
    )
    startup_extensions = sorted(
        (set(app.preloaded_extensions or []) | (extension_names - lazy_extensions))
        & extension_names
    )

    scripts_html = "\n    ".join(script_tags)
    preloads_html = "\n    ".join(preload_tags)
    preload_config_html = (
        f"<script{nonce_attr}>window.__REFAST_PRELOADED_FEATURES__ = "
        f"{_safe_json_for_script(startup_features)};"
        "window.__REFAST_STARTUP_FEATURES__ = "
        f"{_safe_json_for_script(startup_features)};"
        "window.__REFAST_LAZY_FEATURES__ = "
        f"{_safe_json_for_script(sorted(lazy_features))};"
        "window.__REFAST_EXTENSIONS_READY__ = "
        f"{str(not bool(extension_script_map)).lower()};"
        "window.__REFAST_EXTENSION_SCRIPT_MAP__ = "
        f"{_safe_json_for_script(extension_script_map)};"
        "window.__REFAST_EXTENSION_COMPONENT_MAP__ = "
        f"{_safe_json_for_script(extension_component_map)};"
        "window.__REFAST_EXTENSION_LOADED__ = "
        "window.__REFAST_EXTENSION_LOADED__ || {};"
        f"window.__REFAST_DEBUG__ = {str(app.debug).lower()};"
        "</script>"
    )

    ext_styles_html = "\n    ".join(extension_styles)

    # Extensions are IIFE scripts that need window.RefastClient.
    # We inject a runtime loader that can preload startup extensions and
    # lazily load the rest on demand by component type.
    ext_loader_html = ""
    if extension_script_map:
        script_map_json = _safe_json_for_script(extension_script_map)
        component_map_json = _safe_json_for_script(extension_component_map)
        startup_extensions_json = _safe_json_for_script(startup_extensions)
        ext_loader_html = f"""<script type="module"{nonce_attr}>
        window.__REFAST_EXTENSIONS_READY__ = false;
        window.__REFAST_EXTENSION_SCRIPT_MAP__ = {script_map_json};
        window.__REFAST_EXTENSION_COMPONENT_MAP__ = {component_map_json};
        window.__REFAST_EXTENSION_LOADED__ = window.__REFAST_EXTENSION_LOADED__ || {{}};

        const startupExtensions = {startup_extensions_json};
        const extensionPromises = {{}};

        function loadScript(url, extName) {{
            return new Promise((resolve) => {{
                const existing = Array.from(document.querySelectorAll('script[data-refast-ext]')).find(
                    (el) => el.getAttribute('data-refast-ext') === extName && el.getAttribute('src') === url
                );
                if (existing) {{
                    if (existing.dataset.refastLoaded === '1') {{
                        resolve(true);
                        return;
                    }}

                    const onLoad = () => resolve(true);
                    const onError = () => resolve(false);
                    existing.addEventListener('load', onLoad, {{ once: true }});
                    existing.addEventListener('error', onError, {{ once: true }});
                    return;
                }}
                const s = document.createElement('script');
                s.src = url;
                s.async = true;
                s.setAttribute('data-refast-ext', extName);
                const cspMeta = document.querySelector('meta[name="csp-nonce"]');
                if (cspMeta) {{
                    const nonce = cspMeta.getAttribute('content');
                    if (nonce) s.setAttribute('nonce', nonce);
                }}
                s.onload = () => {{
                    s.dataset.refastLoaded = '1';
                    resolve(true);
                }};
                s.onerror = () => resolve(false);
                document.body.appendChild(s);
            }});
        }}

        window.__REFAST_LOAD_EXTENSION__ = function(name) {{
            if (window.__REFAST_EXTENSION_LOADED__[name]) {{
                window.dispatchEvent(new CustomEvent('refast:extension-loaded', {{ detail: {{ name }} }}));
                return Promise.resolve();
            }}

            if (extensionPromises[name]) {{
                return extensionPromises[name];
            }}

            const urls = (window.__REFAST_EXTENSION_SCRIPT_MAP__ || {{}})[name] || [];
            extensionPromises[name] = Promise.all(urls.map((url) => loadScript(url, name))).then((results) => {{
                const loaded = results.every(Boolean);
                if (loaded) {{
                    window.__REFAST_EXTENSION_LOADED__[name] = true;
                    window.dispatchEvent(new CustomEvent('refast:extension-loaded', {{ detail: {{ name }} }}));
                    return;
                }}

                delete extensionPromises[name];
            }});
            return extensionPromises[name];
        }};

        function loadStartupExtensions() {{
            if (startupExtensions.length === 0) {{
                window.__REFAST_EXTENSIONS_READY__ = true;
                window.dispatchEvent(new CustomEvent('refast:extensions-ready'));
                return;
            }}

            Promise.all(startupExtensions.map((name) => window.__REFAST_LOAD_EXTENSION__(name))).finally(() => {{
                window.__REFAST_EXTENSIONS_READY__ = true;
                window.dispatchEvent(new CustomEvent('refast:extensions-ready'));
            }});
        }}

        if (window.RefastClient) {{
            loadStartupExtensions();
        }} else {{
            window.addEventListener('refast:ready', loadStartupExtensions, {{ once: true }});
        }}
    </script>"""  # noqa: E501

    # --- Theme CSS variable overrides ---
    theme_style = ""
    if app.theme is not None:
        css_vars = app.theme.to_css_variables()
        if css_vars:
            safe_css_vars = _escape_inline_style(css_vars)
            theme_style = f"<style data-refast-theme{nonce_attr}>\n{safe_css_vars}\n</style>"

    # --- Favicon ---
    favicon_tag = ""
    if app.favicon:
        validated_favicon = _validate_asset_url(app.favicon, "favicon URL")
        favicon_tag = f'<link rel="icon" href="{html.escape(validated_favicon, quote=True)}">'

    # --- Extra <head> tags ---
    head_tags_html = "\n    ".join(app._head_tags) if app._head_tags else ""

    # --- Custom CSS (after extension CSS so user overrides win) ---
    custom_css_parts: list[str] = []
    for entry in app._custom_css:
        is_url, val = _classify_custom_asset(entry)
        if is_url:
            custom_css_parts.append(
                f'<link rel="stylesheet" href="{html.escape(val, quote=True)}">'
            )
        else:
            custom_css_parts.append(f"<style{nonce_attr}>{_escape_inline_style(val)}</style>")
    custom_css_html = "\n    ".join(custom_css_parts)

    # --- Custom JS (after client + extension scripts so globals exist) ---
    custom_js_parts: list[str] = []
    for entry in app._custom_js:
        is_url, val = _classify_custom_asset(entry)
        if is_url:
            custom_js_parts.append(f'<script src="{html.escape(val, quote=True)}"></script>')
        else:
            custom_js_parts.append(f"<script{nonce_attr}>{_escape_inline_script(val)}</script>")
    custom_js_html = "\n    ".join(custom_js_parts)

    escaped_title = html.escape(app.title, quote=True)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    {csp_meta_tag}
    <title>{escaped_title}</title>
    {favicon_tag}
    {client_css}
    {preloads_html}
    {theme_style}
    {ext_styles_html}
    {custom_css_html}
    {head_tags_html}
    <style{nonce_attr}>
        @keyframes refast-spin {{ to {{ transform: rotate(360deg); }} }}
        #refast-loading-overlay {{
            position: fixed;
            inset: 0;
            display: flex;
            align-items: center;
            justify-content: center;
            background: #ffffff;
            z-index: 9999;
        }}
        @media (prefers-color-scheme: dark) {{
            #refast-loading-overlay {{ background: #09090b; }}
        }}
        #refast-loading-spinner {{
            width: 2rem;
            height: 2rem;
            border-radius: 50%;
            border: 4px solid #e2e8f0;
            border-top-color: #3b82f6;
            animation: refast-spin 0.7s linear infinite;
        }}
        @media (prefers-color-scheme: dark) {{
            #refast-loading-spinner {{ border-color: #27272a; border-top-color: #3b82f6; }}
        }}
    </style>
</head>
<body>
    <div id="refast-loading-overlay" aria-label="Loading" role="status">
        <div id="refast-loading-spinner"></div>
    </div>
    <div id="refast-root"></div>
    {preload_config_html}
    {scripts_html}
    {ext_loader_html}
    {custom_js_html}
</body>
</html>"""

"""Unit tests for Refast asset pipeline security, CSP nonce, and caching."""

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from refast import RefastApp
from refast.assets import (
    ALL_FEATURE_CHUNKS,
    _asset_version_cache,
    _client_css_cache,
    _load_manifest,
    _manifest_cache,
    _safe_json_for_script,
    get_static_file_version,
    render_html_shell,
)
from refast.extensions import Extension
from refast.theme import Theme


class _MockExtension(Extension):
    name = "mock-ext"
    version = "1.0.0"

    def __init__(self, scripts=None, styles=None, name="mock-ext"):
        self.name = name
        self._scripts = scripts or []
        self._styles = styles or []
        super().__init__()

    def get_script_urls(self) -> list[str]:
        return list(self._scripts)

    def get_style_urls(self) -> list[str]:
        return list(self._styles)


class TestSafeJsonForScript:
    """Tests for _safe_json_for_script escaping."""

    def test_escapes_html_and_unicode_line_separators(self):
        payload = {
            "xss": "</script><script>alert('x&y')</script>",
            "sep": "a\u2028b\u2029c",
        }
        encoded = _safe_json_for_script(payload)
        assert "<" not in encoded
        assert ">" not in encoded
        assert "&" not in encoded
        assert "\u2028" not in encoded
        assert "\u2029" not in encoded
        assert "\\u003c/script\\u003e" in encoded
        assert "\\u0026" in encoded
        assert json.loads(encoded) == payload

    def test_extension_script_breakout_is_neutralized(self):
        ext = _MockExtension(
            name="evil</script><script>alert(1)</script>",
            scripts=["/static/ext/safe.js"],
        )
        app = RefastApp(auto_discover_extensions=False, extensions=[ext])
        html = render_html_shell(app)

        # Ensure raw closing script tag from extension name never appears
        assert "</script><script>alert(1)</script>" not in html
        assert "\\u003c/script\\u003e" in html


class TestHtmlAttributeAndTagEscaping:
    """Tests for escaping title, favicon, extension URLs, and inline blocks."""

    def test_title_is_html_escaped(self):
        app = RefastApp(
            title='App</title><script>alert("xss")</script>',
            auto_discover_extensions=False,
        )
        html = render_html_shell(app)
        expected = (
            "<title>App&lt;/title&gt;&lt;script&gt;"
            "alert(&quot;xss&quot;)&lt;/script&gt;</title>"
        )
        assert expected in html
        assert '<script>alert("xss")</script>' not in html

    def test_favicon_attribute_injection_is_escaped(self):
        app = RefastApp(
            favicon='/fav.ico" onload="alert(1)',
            auto_discover_extensions=False,
        )
        html = render_html_shell(app)
        assert '<link rel="icon" href="/fav.ico&quot; onload=&quot;alert(1)">' in html
        assert 'onload="alert(1)"' not in html

    def test_extension_style_url_is_escaped(self):
        ext = _MockExtension(styles=['/static/ext/mock/a.css" onload="alert(1)'])
        app = RefastApp(auto_discover_extensions=False, extensions=[ext])
        html = render_html_shell(app)
        assert 'href="/static/ext/mock/a.css&quot; onload=&quot;alert(1)"' in html

    def test_custom_css_and_js_urls_are_escaped(self):
        app = RefastApp(
            custom_css='/static/a.css" onload="alert(1)',
            custom_js='https://cdn.example.com/a.js" onload="alert(1)',
            auto_discover_extensions=False,
        )
        html = render_html_shell(app)
        assert 'href="/static/a.css&quot; onload=&quot;alert(1)"' in html
        assert 'src="https://cdn.example.com/a.js&quot; onload=&quot;alert(1)"' in html

    def test_inline_style_breakout_is_escaped_case_insensitively(self):
        app = RefastApp(
            custom_css="body { color: red; }</STYLE><script>alert(1)</script></Style>",
            auto_discover_extensions=False,
        )
        html = render_html_shell(app)
        assert "</STYLE>" not in html
        assert "</Style>" not in html
        assert "<\\/STYLE>" in html
        assert "<\\/Style>" in html

    def test_inline_script_breakout_is_escaped_case_insensitively(self):
        app = RefastApp(
            custom_js="const a = '</script><img onerror=alert(1)>'; const b = '</ScRiPt>';",
            auto_discover_extensions=False,
        )
        html = render_html_shell(app)
        assert "</script><img" not in html
        assert "</ScRiPt>" not in html
        assert "<\\/script>" in html
        assert "<\\/ScRiPt>" in html

    def test_theme_style_breakout_defense_in_depth(self):
        # Simulate a theme object returning raw </style> to verify assets.py defense-in-depth
        theme = Theme()
        app = RefastApp(theme=theme, auto_discover_extensions=False)
        with patch.object(
            Theme,
            "to_css_variables",
            return_value="body { font-family: </style>; }",
        ):
            html = render_html_shell(app)
        assert "<style data-refast-theme>\nbody { font-family: <\\/style>; }\n</style>" in html


class TestUrlSchemeValidation:
    """Tests for URL scheme validation on favicon, extensions, and custom assets."""

    @pytest.mark.parametrize(
        "bad_url",
        [
            "javascript:alert(1)",
            "  JaVaScRiPt:alert(1)",
            "java\tscript:alert(1)",
            "vbscript:msgbox(1)",
            "data:text/html,<script>alert(1)</script>",
            "//evil.com/favicon.ico",
            "ftp://example.com/favicon.ico",
            "https://example.com/fav.ico\r\nX-Inject: 1",
        ],
    )
    def test_favicon_rejects_unsafe_urls(self, bad_url):
        app = RefastApp(favicon=bad_url, auto_discover_extensions=False)
        with pytest.raises(ValueError):
            render_html_shell(app)

    @pytest.mark.parametrize(
        "good_url",
        [
            "/static/favicon.ico",
            "https://example.com/favicon.ico",
            "http://localhost:8000/favicon.ico",
        ],
    )
    def test_favicon_allows_safe_urls(self, good_url):
        app = RefastApp(favicon=good_url, auto_discover_extensions=False)
        html = render_html_shell(app)
        assert f'<link rel="icon" href="{good_url}">' in html

    @pytest.mark.parametrize(
        "bad_url",
        [
            "javascript:alert(1)",
            "vbscript:msgbox(1)",
            "data:text/css,body{}",
            "//evil.com/ext.css",
        ],
    )
    def test_extension_urls_reject_unsafe_schemes(self, bad_url):
        ext_style = _MockExtension(styles=[bad_url])
        app1 = RefastApp(auto_discover_extensions=False, extensions=[ext_style])
        with pytest.raises(ValueError):
            render_html_shell(app1)

        ext_script = _MockExtension(scripts=[bad_url])
        app2 = RefastApp(auto_discover_extensions=False, extensions=[ext_script])
        with pytest.raises(ValueError):
            render_html_shell(app2)

    @pytest.mark.parametrize(
        "bad_entry",
        [
            "javascript:alert(1)",
            "vbscript:msgbox(1)",
            "data:text/javascript,alert(1)",
            "java\tscript:alert(1)",
            "http:evil.com/a.js",
            "https://example.com/a.js\nInjected",
        ],
    )
    def test_custom_css_and_js_reject_unsafe_url_schemes(self, bad_entry):
        app_css = RefastApp(custom_css=bad_entry, auto_discover_extensions=False)
        with pytest.raises(ValueError):
            render_html_shell(app_css)

        app_js = RefastApp(custom_js=bad_entry, auto_discover_extensions=False)
        with pytest.raises(ValueError):
            render_html_shell(app_js)

    def test_inline_css_with_data_url_inside_rule_still_allowed(self):
        css = "body { background-image: url('data:image/png;base64,AAAA'); }"
        app = RefastApp(custom_css=css, auto_discover_extensions=False)
        html = render_html_shell(app)
        assert f"<style>{css}</style>" in html

    def test_inline_js_starting_with_double_slash_comment_treated_as_inline(self):
        js = "// startup comment\nconsole.log('ok');"
        app = RefastApp(custom_js=js, auto_discover_extensions=False)
        html = render_html_shell(app)
        assert f"<script>{js}</script>" in html
        assert '<script src="// startup' not in html


class TestCspNonce:
    """Tests for csp_nonce propagation and validation in render_html_shell."""

    def test_csp_nonce_attached_to_inline_tags_and_meta(self):
        nonce = "AbCdEf123456_-+/="
        ext = _MockExtension(scripts=["/static/ext/m/a.js"])
        app = RefastApp(
            theme=Theme(radius="0.5rem"),
            custom_css="body { margin: 0; }",
            custom_js="console.log(1);",
            extensions=[ext],
            auto_discover_extensions=False,
        )
        html = render_html_shell(app, csp_nonce=nonce)

        assert f'<meta name="csp-nonce" content="{nonce}">' in html
        assert f'<style data-refast-theme nonce="{nonce}">' in html
        assert f'<style nonce="{nonce}">body {{ margin: 0; }}</style>' in html
        assert f'<style nonce="{nonce}">\n        @keyframes refast-spin' in html
        assert f'<script nonce="{nonce}">window.__REFAST_PRELOADED_FEATURES__' in html
        assert f'<script type="module" nonce="{nonce}">' in html
        assert f'<script nonce="{nonce}">console.log(1);</script>' in html

    def test_csp_nonce_omitted_when_none(self):
        app = RefastApp(custom_css="body {}", custom_js="x();", auto_discover_extensions=False)
        html = render_html_shell(app)
        assert 'name="csp-nonce"' not in html
        assert " nonce=" not in html

    @pytest.mark.parametrize(
        "bad_nonce",
        [
            "",
            'abc" onclick="alert(1)',
            "abc<script>",
            "abc def",
            "abc\ndef",
            "abc;def",
        ],
    )
    def test_invalid_csp_nonce_raises_value_error(self, bad_nonce):
        app = RefastApp(auto_discover_extensions=False)
        with pytest.raises(ValueError, match="csp_nonce"):
            render_html_shell(app, csp_nonce=bad_nonce)


class TestFeatureChunkValidation:
    """Tests for filtering preloaded_features and lazy_features against ALL_FEATURE_CHUNKS."""

    def test_unknown_features_are_filtered_out(self):
        app = RefastApp(
            preloaded_features=["charts", "<script>alert(1)</script>", "bogus"],
            lazy_features=["icons", "unknown_feature"],
            auto_discover_extensions=False,
        )
        html = render_html_shell(app)

        assert "bogus" not in html
        assert "unknown_feature" not in html
        assert "\\u003cscript\\u003ealert(1)" not in html

        expected_startup = sorted({"charts"} | (ALL_FEATURE_CHUNKS - {"icons"}))
        assert f"window.__REFAST_STARTUP_FEATURES__ = {json.dumps(expected_startup)};" in html
        assert 'window.__REFAST_LAZY_FEATURES__ = ["icons"];' in html


class TestManifestAndCssCaching:
    """Tests for mtime-keyed caching of _load_manifest and _has_client_css."""

    def setup_method(self):
        _manifest_cache.clear()
        _client_css_cache.clear()
        _asset_version_cache.clear()

    def test_manifest_cache_hits_and_invalidates_on_mtime_change(self, tmp_path):
        manifest_path = tmp_path / "manifest.json"
        data1 = {
            "src/index.tsx": {
                "file": "refast-client.js",
                "isEntry": True,
                "name": "refast-client",
            }
        }
        manifest_path.write_text(json.dumps(data1), encoding="utf-8")

        with patch("refast.assets.STATIC_DIR", tmp_path):
            with patch.object(Path, "read_text", wraps=manifest_path.read_text) as mock_read:
                # First call reads from disk
                res1 = _load_manifest(use_cache=True)
                assert res1 == data1
                assert mock_read.call_count == 1

                # Second call uses cache (no disk read)
                res2 = _load_manifest(use_cache=True)
                assert res2 == data1
                assert mock_read.call_count == 1

                # Update file and bump mtime explicitly
                data2 = {
                    "src/index.tsx": {
                        "file": "refast-client-v2.js",
                        "isEntry": True,
                        "name": "refast-client",
                    }
                }
                manifest_path.write_text(json.dumps(data2), encoding="utf-8")
                old_mtime = manifest_path.stat().st_mtime_ns
                os.utime(manifest_path, ns=(old_mtime + 1_000_000_000, old_mtime + 1_000_000_000))

                res3 = _load_manifest(use_cache=True)
                assert res3 == data2
                assert mock_read.call_count == 2

    def test_render_html_shell_caches_in_prod_and_bypasses_in_debug(self, tmp_path):
        manifest_path = tmp_path / "manifest.json"
        manifest_payload = {
            "a": {"file": "refast-client.js", "isEntry": True, "name": "refast-client"}
        }
        manifest_path.write_text(
            json.dumps(manifest_payload),
            encoding="utf-8",
        )
        css_path = tmp_path / "refast-client.css"
        css_path.write_text("body {}", encoding="utf-8")

        prod_app = RefastApp(debug=False, auto_discover_extensions=False)
        debug_app = RefastApp(debug=True, auto_discover_extensions=False)

        with patch("refast.assets.STATIC_DIR", tmp_path):
            with patch.object(Path, "read_text", wraps=manifest_path.read_text) as mock_read:
                with patch.object(Path, "exists", wraps=css_path.exists) as mock_exists:
                    html1 = render_html_shell(prod_app)
                    html2 = render_html_shell(prod_app)
                    assert "/static/refast-client.css" in html1
                    assert html1 == html2
                    assert mock_read.call_count == 1
                    assert mock_exists.call_count == 1

                    # Debug mode bypasses both caches on every call
                    render_html_shell(debug_app)
                    render_html_shell(debug_app)
                    assert mock_read.call_count == 3
                    assert mock_exists.call_count == 3

    def test_asset_version_cache_hits_and_invalidates_on_change(self, tmp_path):
        entry_js = tmp_path / "refast-client.js"
        entry_js.write_bytes(b"console.log('v1');")

        with patch.object(Path, "read_bytes", wraps=entry_js.read_bytes) as mock_read_bytes:
            v1 = get_static_file_version("refast-client.js", use_cache=True, static_dir=tmp_path)
            v1_cached = get_static_file_version(
                "refast-client.js", use_cache=True, static_dir=tmp_path
            )
            assert v1 is not None and len(v1) == 12
            assert v1 == v1_cached
            assert mock_read_bytes.call_count == 1

            entry_js.write_bytes(b"console.log('v2-updated');")
            old_mtime = entry_js.stat().st_mtime_ns
            os.utime(entry_js, ns=(old_mtime + 1_000_000_000, old_mtime + 1_000_000_000))

            v2 = get_static_file_version("refast-client.js", use_cache=True, static_dir=tmp_path)
            assert v2 is not None and v2 != v1
            assert mock_read_bytes.call_count == 2

        assert get_static_file_version("missing.js", use_cache=True, static_dir=tmp_path) is None

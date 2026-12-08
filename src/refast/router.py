"""FastAPI router integration for Refast."""

import asyncio
import builtins
import inspect
import json
import logging
import re
import time
import typing
import unicodedata
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import (
    APIRouter,
    File,
    HTTPException,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, PydanticSchemaGenerationError, TypeAdapter, ValidationError

from refast.assets import (
    STATIC_DIR,
    render_html_shell,
)
from refast.assets import (
    UNSAFE_CONTENT_TYPES as _UNSAFE_CONTENT_TYPES,
)
from refast.models.messages import client_message_adapter
from refast.utils.json_safe import sanitize_json_value

if TYPE_CHECKING:
    from refast.app import RefastApp
    from refast.context import Context
    from refast.models.messages import (
        CallbackMessage,
        EventMessage,
        NavigateMessage,
        PingMessage,
        StoreInitMessage,
        SubscribeMessage,
        UnsubscribeMessage,
    )


logger = logging.getLogger(__name__)


# UUID format for validating file IDs received from URLs.
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

_UPLOAD_CHUNK_SIZE = 65536  # 64 KiB streaming read chunk size
_DEFAULT_WS_RATE_BURST = 120
_DEFAULT_WS_RATE_PER_SEC = 60.0


class _TokenBucket:
    """Simple per-connection monotonic token-bucket rate limiter."""

    def __init__(self, capacity: float, refill_rate: float) -> None:
        self.capacity = float(capacity)
        self.refill_rate = float(refill_rate)
        self._tokens = float(capacity)
        self._last_refill = time.monotonic()

    def consume(self, tokens: float = 1.0) -> bool:
        now = time.monotonic()
        elapsed = max(0.0, now - self._last_refill)
        self._last_refill = now
        self._tokens = min(self.capacity, self._tokens + elapsed * self.refill_rate)
        if self._tokens >= tokens:
            self._tokens -= tokens
            return True
        return False


def _normalize_origin(origin: str) -> tuple[str, str] | None:
    """Parse and normalize an HTTP(S) Origin header to ``(scheme, host[:port])``.

    Returns ``None`` for invalid, non-HTTP(S), or ``"null"`` origins.
    """
    if not origin or not isinstance(origin, str):
        return None
    trimmed = origin.strip()
    if not trimmed or trimmed.lower() == "null":
        return None
    try:
        parsed = urllib.parse.urlsplit(trimmed)
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        return None
    if not parsed.hostname:
        return None
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    host = parsed.hostname.lower()
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    default_port = 443 if scheme == "https" else 80
    if port is not None and port != default_port:
        netloc = f"{host}:{port}"
    else:
        netloc = host
    return scheme, netloc


def _normalize_host(host_header: str, scheme: str) -> str | None:
    """Normalize a request ``Host`` header for comparison against a normalized Origin."""
    if not host_header:
        return None
    try:
        parsed = urllib.parse.urlsplit(f"{scheme}://{host_header.strip()}")
    except ValueError:
        return None
    if not parsed.hostname:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    host = parsed.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    default_port = 443 if scheme == "https" else 80
    if port is not None and port != default_port:
        return f"{host}:{port}"
    return host


def _parse_url(raw_path: str) -> tuple[str, dict[str, str], str]:
    """Split a raw URL path (possibly with a query string) into components.

    Returns:
        ``(pathname, query_params, query_string)`` where *pathname* has trailing
        slashes stripped, *query_params* is a ``dict[str, str]`` (last value
        wins for duplicate keys), and *query_string* is the raw query fragment
        without the leading ``?``.
    """
    parsed = urllib.parse.urlparse(raw_path)
    pathname = parsed.path if parsed.path else "/"
    if pathname != "/" and pathname.endswith("/"):
        pathname = pathname.rstrip("/")
    qs = parsed.query
    query_params: dict[str, str] = (
        {k: v[-1] for k, v in urllib.parse.parse_qs(qs).items()} if qs else {}
    )
    return pathname, query_params, qs


def _match_allowed_prop(key: str, allowed_props: list[str]) -> bool:
    """Return True if *key* matches any exact name or regex pattern in *allowed_props*."""
    for pattern in allowed_props:
        if key == pattern:
            return True
        try:
            if re.fullmatch(pattern, key) is not None:
                return True
        except re.error:
            continue
    return False


def _filter_client_data(
    callback_data: dict[str, Any],
    allowed_props: list[str] | None,
) -> dict[str, Any]:
    """Filter client-supplied callback data to keys allowed by *allowed_props*."""
    if not isinstance(callback_data, dict):
        return {}
    if allowed_props is None:
        return dict(callback_data)
    return {k: v for k, v in callback_data.items() if _match_allowed_prop(k, allowed_props)}


def _resolve_param_annotation(
    callback: Callable[..., Any],
    name: str,
    param: inspect.Parameter,
    hints: dict[str, Any],
) -> Any:
    """Resolve a parameter's type annotation safely, handling forward-ref fallbacks.

    When ``typing.get_type_hints(callback)`` fails as a whole (for example because
    of ``from __future__ import annotations`` combined with an unresolvable
    ``TYPE_CHECKING`` or local forward reference on another parameter), each
    parameter's string annotation is evaluated individually against the
    callback's globals and closure locals so typed parameters (e.g.
    ``list[int]``, ``int | None``, module-level ``BaseModel``) are still
    validated strictly.
    """
    if name in hints:
        return hints[name]
    ann = param.annotation
    if ann is inspect.Parameter.empty:
        return inspect.Parameter.empty
    if isinstance(ann, str):
        func_globals = getattr(callback, "__globals__", None)
        globalns: dict[str, Any] = dict(func_globals) if isinstance(func_globals, dict) else {}
        localns: dict[str, Any] = {}
        closure = getattr(callback, "__closure__", None)
        code = getattr(callback, "__code__", None)
        if closure and code and len(closure) == len(code.co_freevars):
            for var_name, cell in zip(code.co_freevars, closure):
                try:
                    localns[var_name] = cell.cell_contents
                except ValueError:
                    pass
        try:
            return typing.ForwardRef(ann)._evaluate(
                globalns, localns, recursive_guard=frozenset()
            )
        except Exception:
            if ann in globalns:
                return globalns[ann]
            if ann in builtins.__dict__:
                return builtins.__dict__[ann]
            return ann
    return ann


def _is_pydantic_model_type(annotation: Any) -> bool:
    try:
        return isinstance(annotation, type) and issubclass(annotation, BaseModel)
    except TypeError:
        return False


def _validate_param_value(annotation: Any, value: Any, *, is_bound_arg: bool) -> Any:
    """Validate *value* against *annotation* via Pydantic ``TypeAdapter``."""
    if annotation is inspect.Parameter.empty or annotation is Any or isinstance(annotation, str):
        return value
    try:
        adapter = TypeAdapter(annotation)
    except (PydanticSchemaGenerationError, TypeError):
        # Non-Pydantic custom Python classes (e.g. server-pinned dependency objects)
        # cannot build a Pydantic schema; allow them through safely.
        if is_bound_arg:
            return value
        return value
    return adapter.validate_python(value)


def _filter_callback_kwargs(
    callback: Callable[..., Any],
    event_data_raw: dict[str, Any],
    callback_data: dict[str, Any],
    *,
    bound_args: dict[str, Any] | None = None,
    allowed_props: list[str] | None = None,
) -> dict[str, Any]:
    """Build the validated keyword-argument dict to pass to a callback.

    Merges *event_data_raw* (DOM event fields), filtered *callback_data*
    (prop-store values allowed by *allowed_props*), and server-pinned
    *bound_args* (merged LAST so client payloads can NEVER overwrite them).
    Validates all typed parameters using Pydantic ``TypeAdapter`` (including
    primitives, generics, unions, and ``BaseModel`` subclasses).

    ``ctx`` (and the first positional parameter) is always excluded because the
    router passes ``ctx`` as the first positional argument.
    """
    sig = inspect.signature(callback)
    params = sig.parameters

    try:
        hints = typing.get_type_hints(callback)
    except Exception:
        hints = {}

    safe_event = dict(event_data_raw) if isinstance(event_data_raw, dict) else {}
    safe_client_data = _filter_client_data(callback_data, allowed_props)
    pinned = dict(bound_args) if isinstance(bound_args, dict) else {}

    # Server-pinned bound_args are merged LAST so client input can never override them.
    combined: dict[str, Any] = {**safe_event, **safe_client_data, **pinned}
    kwargs: dict[str, Any] = {}

    excluded_names: set[str] = {"ctx"}
    param_items = list(params.items())
    if param_items:
        first_name, first_param = param_items[0]
        if first_param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            excluded_names.add(first_name)

    for name, param in param_items:
        if name in excluded_names:
            continue

        annotation = _resolve_param_annotation(callback, name, param, hints)

        if param.kind == inspect.Parameter.VAR_KEYWORD:
            for k, v in combined.items():
                if k not in kwargs and k not in excluded_names:
                    kwargs[k] = _validate_param_value(annotation, v, is_bound_arg=(k in pinned))
            continue

        if _is_pydantic_model_type(annotation):
            if name in combined and isinstance(combined[name], annotation):
                kwargs[name] = combined[name]
            elif name in combined and isinstance(combined[name], dict):
                kwargs[name] = annotation.model_validate(combined[name])
            else:
                kwargs[name] = annotation.model_validate(combined)
        elif name in combined:
            kwargs[name] = _validate_param_value(
                annotation,
                combined[name],
                is_bound_arg=(name in pinned),
            )

    return kwargs


def _filter_error_handler_kwargs(
    error_handler: Callable[..., Any],
    combined: dict[str, Any],
) -> dict[str, Any]:
    """Filter kwargs for a callback ``on_error(ctx, exc, ...)`` handler.

    Excludes the first two positional parameters (``ctx``, ``exc``) so client
    payload keys like ``"ctx"`` or ``"exc"`` can never cause ``TypeError``.
    """
    sig = inspect.signature(error_handler)
    params = list(sig.parameters.items())

    excluded: set[str] = {"ctx", "exc"}
    positional_count = 0
    for name, param in params:
        if param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            if positional_count < 2:
                excluded.add(name)
                positional_count += 1

    kwargs: dict[str, Any] = {}
    has_var_keyword = any(p.kind == inspect.Parameter.VAR_KEYWORD for _, p in params)

    for name, param in params:
        if name in excluded:
            continue
        if param.kind == inspect.Parameter.VAR_KEYWORD:
            continue
        if name in combined:
            kwargs[name] = combined[name]

    if has_var_keyword:
        for k, v in combined.items():
            if k not in excluded and k not in kwargs:
                kwargs[k] = v

    return kwargs


async def _invoke_callable(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Invoke either an ``async def`` or synchronous ``def`` callable cleanly."""
    if inspect.iscoroutinefunction(func) or inspect.iscoroutinefunction(
        getattr(func, "__call__", None)
    ):
        return await func(*args, **kwargs)
    result = await asyncio.to_thread(func, *args, **kwargs)
    if inspect.isawaitable(result):
        result = await result
    return result


class RefastRouter:
    """
    FastAPI router that serves Refast pages.

    This router provides:
    - GET endpoints for each registered page
    - WebSocket endpoint for real-time updates
    - Static file serving for the React client
    """

    def __init__(self, app: "RefastApp"):
        self.app = app
        self.api_router = APIRouter()
        # Track contexts per WebSocket connection to preserve state
        self._websocket_contexts: dict[WebSocket, Context] = {}
        # Dispatch table: message type → handler coroutine method
        self._message_dispatch = {
            "callback": self._on_callback,
            "store_init": self._on_store_init,
            "navigate": self._on_navigate,
            "event": self._on_event,
            "subscribe": self._on_subscribe,
            "unsubscribe": self._on_unsubscribe,
            "ping": self._on_ping,
        }
        self._setup_routes()

    def _setup_routes(self) -> None:
        """Set up all routes."""
        # WebSocket endpoint
        self.api_router.add_api_websocket_route(
            "/ws",
            self._websocket_handler,
        )

        # API endpoint for fetching page component tree (used for refresh)
        self.api_router.add_api_route(
            "/api/page",
            self._api_page_handler,
            methods=["GET"],
        )

        # Extension static file serving (must be before general static route)
        self.api_router.add_api_route(
            "/static/ext/{extension_name}/{filename:path}",
            self._extension_static_handler,
            methods=["GET"],
        )

        # Static file serving for Refast client
        self.api_router.add_api_route(
            "/static/{filename:path}",
            self._static_handler,
            methods=["GET"],
        )

        # File upload endpoint
        self.api_router.add_api_route(
            "/api/upload",
            self._upload_handler,
            methods=["POST"],
        )

        # File serving endpoint (used for create_file_url results)
        self.api_router.add_api_route(
            "/api/file/{file_id}",
            self._file_handler,
            methods=["GET"],
        )

        # Page routes are added dynamically
        self.api_router.add_api_route(
            "/{path:path}",
            self._page_handler,
            methods=["GET"],
            response_class=HTMLResponse,
        )

    async def _static_handler(self, request: Request, filename: str) -> Response:
        """Serve static files, with support for pre-compressed variants."""
        if not filename or "\x00" in filename or "\\" in filename or filename.startswith("/"):
            return HTMLResponse(content="Not Found", status_code=404)

        file_path = STATIC_DIR / filename

        # Prevent path traversal: resolved path must stay inside STATIC_DIR.
        try:
            resolved = file_path.resolve()
            resolved.relative_to(STATIC_DIR.resolve())
        except (ValueError, OSError):
            return HTMLResponse(content="Not Found", status_code=404)

        if not resolved.exists() or not resolved.is_file():
            return HTMLResponse(content="Not Found", status_code=404)

        # Determine content type
        content_type = "application/octet-stream"
        suffix = resolved.suffix.lower()
        if suffix == ".js":
            content_type = "application/javascript"
        elif suffix == ".css":
            content_type = "text/css"
        elif suffix == ".html":
            content_type = "text/html"
        elif suffix == ".json":
            content_type = "application/json"
        elif suffix == ".svg":
            content_type = "image/svg+xml"
        elif suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
            content_type = f"image/{suffix[1:]}"

        # Try pre-compressed variant using async FileResponse (never blocks event loop)
        accept_encoding = request.headers.get("accept-encoding", "")
        if suffix in (".js", ".css", ".json", ".svg", ".html"):
            if "br" in accept_encoding:
                br_path = resolved.with_suffix(resolved.suffix + ".br")
                if br_path.is_file():
                    return FileResponse(
                        br_path,
                        media_type=content_type,
                        headers={
                            "Content-Encoding": "br",
                            "Vary": "Accept-Encoding",
                        },
                    )
            if "gzip" in accept_encoding:
                gz_path = resolved.with_suffix(resolved.suffix + ".gz")
                if gz_path.is_file():
                    return FileResponse(
                        gz_path,
                        media_type=content_type,
                        headers={
                            "Content-Encoding": "gzip",
                            "Vary": "Accept-Encoding",
                        },
                    )

        return FileResponse(resolved, media_type=content_type)

    async def _extension_static_handler(self, extension_name: str, filename: str) -> Response:
        """Serve static files from extensions."""
        extension = self.app.get_extension(extension_name)

        if extension is None:
            return JSONResponse(content={"error": "Extension not found"}, status_code=404)

        file_path = extension.get_static_file_path(filename)

        if file_path is None:
            return JSONResponse(content={"error": "File not found"}, status_code=404)

        # Determine content type
        content_type = "application/octet-stream"
        suffix = file_path.suffix.lower()
        if suffix == ".js":
            content_type = "application/javascript"
        elif suffix == ".css":
            content_type = "text/css"
        elif suffix == ".html":
            content_type = "text/html"
        elif suffix == ".json":
            content_type = "application/json"
        elif suffix == ".svg":
            content_type = "image/svg+xml"
        elif suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
            content_type = f"image/{suffix[1:]}"

        return FileResponse(file_path, media_type=content_type)

    async def _upload_handler(
        self,
        request: Request,
        files: list[UploadFile] = File(...),
    ) -> JSONResponse:
        """Handle multipart file uploads with incremental streaming size checks.

        Accepts one or more files via ``multipart/form-data`` under the field
        name ``files``.  Each file is streamed in chunks and aborted immediately
        with ``413`` if per-file or batch size limits are exceeded, rolling back
        any files already stored in the same batch.

        Returns:
            JSON ``{"files": [{id, name, size, content_type}]}``

        Status codes:
            * ``400`` – no files supplied or too many files
            * ``413`` – a file or batch exceeds configured size limits
        """
        if not files:
            return JSONResponse(
                content={"error": "No files provided"},
                status_code=400,
            )

        max_files = self.app.max_upload_files
        if len(files) > max_files:
            return JSONResponse(
                content={"error": f"Too many files: maximum {max_files} per request"},
                status_code=400,
            )

        results = []
        stored_ids: list[str] = []
        store = self.app.file_store
        per_file_limit = store.max_size_bytes
        max_total = self.app.max_upload_size
        total_bytes = 0

        async def _rollback_batch() -> None:
            for fid in stored_ids:
                try:
                    await store.delete_file(fid)
                except Exception:
                    logger.exception("Failed to roll back uploaded file %s", fid)

        for upload in files:
            # Sanitize filename up front so error responses and headers are safe.
            raw_name = upload.filename or "upload"
            sanitized = Path(raw_name).name
            sanitized = "".join(
                c
                for c in sanitized
                if unicodedata.category(c)[0] != "C" and c not in ("/", "\\", "\0")
            ).strip(" .")
            filename = sanitized or "upload"

            # Stream file in 64 KiB chunks to prevent OOM DoS on oversized uploads.
            chunks: list[bytes] = []
            file_bytes = 0
            while True:
                chunk = await upload.read(_UPLOAD_CHUNK_SIZE)
                if not chunk:
                    break
                file_bytes += len(chunk)
                total_bytes += len(chunk)

                if per_file_limit is not None and file_bytes > per_file_limit:
                    await _rollback_batch()
                    return JSONResponse(
                        content={
                            "error": (
                                f"File size exceeds the limit of {per_file_limit} bytes"
                            ),
                            "file": filename,
                        },
                        status_code=413,
                    )

                if max_total is not None and total_bytes > max_total:
                    await _rollback_batch()
                    return JSONResponse(
                        content={"error": "Total upload size exceeds the allowed limit"},
                        status_code=413,
                    )

                chunks.append(chunk)

            data = b"".join(chunks)

            # Sanitize content type: never trust the client for active-content
            # MIME types that browsers can execute.
            _raw_ct_full = upload.content_type or "application/octet-stream"
            raw_ct = _raw_ct_full.split(";")[0].strip().lower()
            content_type = (
                "application/octet-stream" if raw_ct in _UNSAFE_CONTENT_TYPES else _raw_ct_full
            )

            try:
                info = await store.store_file(
                    data, filename, content_type, inline=False, user_upload=True
                )
            except ValueError as exc:
                await _rollback_batch()
                return JSONResponse(
                    content={"error": str(exc), "file": filename},
                    status_code=413,
                )

            stored_ids.append(info.id)
            results.append(info.to_dict())

        return JSONResponse(content={"files": results})

    async def _file_handler(self, file_id: str) -> Response:
        """Serve a stored file by ID.

        Returns ``404`` if the file does not exist or has expired.
        The ``Content-Disposition`` header is set to ``inline`` or
        ``attachment`` according to how the file was stored.
        """
        # Validate file_id format (defense-in-depth; store checks also guard this).
        if not _UUID_RE.match(file_id):
            return JSONResponse(content={"error": "File not found or expired"}, status_code=404)

        store = self.app.file_store
        info = await store.get_file_info(file_id)
        if info is None:
            return JSONResponse(content={"error": "File not found or expired"}, status_code=404)

        data = await store.get_file(file_id)
        if data is None:
            return JSONResponse(content={"error": "File not found or expired"}, status_code=404)

        # Sanitize content type: remap active-content MIME types to a safe
        # binary type so browsers cannot execute uploaded payloads as scripts.
        # Only apply to user-uploaded files — server-generated files (stored
        # via ctx.create_file_url) are developer-controlled and served as-is.
        serve_ct = info.content_type
        if info.user_upload and serve_ct.split(";")[0].strip().lower() in _UNSAFE_CONTENT_TYPES:
            serve_ct = "application/octet-stream"

        # Build Content-Disposition stripping control characters (e.g. \r, \n) to
        # prevent header injection, with legacy ASCII fallback + RFC 5987 filename*.
        disposition = "inline" if info.inline else "attachment"
        safe_name = (
            "".join(c for c in info.name if unicodedata.category(c)[0] != "C").strip() or "download"
        )
        ascii_name = safe_name.encode("ascii", errors="replace").decode().replace('"', "'")
        encoded_name = urllib.parse.quote(safe_name, safe="")
        content_disposition = (
            f"{disposition}; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded_name}"
        )

        headers = {
            "Content-Disposition": content_disposition,
            "Content-Length": str(len(data)),
            "Cache-Control": "private, no-store",
            # Belt-and-suspenders: even though SecurityMiddleware adds this
            # globally, add it here too for deployments that skip the middleware.
            "X-Content-Type-Options": "nosniff",
        }
        if info.inline:
            headers["Content-Security-Policy"] = "sandbox"

        return Response(
            content=data,
            media_type=serve_ct,
            headers=headers,
        )

    async def _page_handler(self, request: Request, path: str = "") -> HTMLResponse:
        """Handle page requests."""
        from refast.context import Context

        # Normalize path
        page_path = f"/{path}" if not path.startswith("/") else path
        if page_path != "/" and page_path.endswith("/"):
            page_path = page_path.rstrip("/")

        # Find the page (supports exact and parameterised routes)
        page_func, _path_params = self.app.match_route(page_path)
        if page_func is None:
            page_func = self.app._pages.get("/")  # Fallback to index

        if page_func is None:
            return HTMLResponse(content="<h1>404 - Page Not Found</h1>", status_code=404)

        # Do NOT call page_func here — components are created (and random IDs
        # assigned) only after the WebSocket connects via the store_init /
        # page_render flow.  Calling it twice caused a visible blink because
        # the initial tree (with one set of IDs) was immediately replaced by
        # the post-WebSocket tree (with a fresh set of IDs).
        ctx = Context(request=request, app=self.app)
        ctx._query_params = dict(request.query_params)
        ctx._query_string = str(request.url.query)
        ctx._path_params = _path_params
        html = self._render_html_shell(None, ctx)
        return HTMLResponse(content=html)

    async def _execute_page_func(
        self, page_func: Callable[..., Any], ctx: "Context", page_path: str
    ) -> Any:
        """Invoke a page function and reject unsupported return values."""
        component = page_func(ctx)
        if inspect.isawaitable(component):
            component = await component
        if component is None:
            func_name = getattr(page_func, "__name__", "<anonymous>")
            raise ValueError(
                f"Page function '{func_name}' for path '{page_path}' returned None. "
                "Page functions must return a component instance."
            )
        return component

    async def _api_page_handler(self, request: Request) -> JSONResponse:
        """Handle API requests for page component tree (used for refresh)."""
        from refast.context import Context

        # Prefer explicit ?path= query param; safely fall back to Referer header.
        explicit_path = request.query_params.get("path")
        if explicit_path is not None:
            page_path, parsed_qs_params, query_string = _parse_url(explicit_path)
            extra_params = {k: v for k, v in request.query_params.items() if k != "path"}
            query_params = {**parsed_qs_params, **extra_params}
            if not query_string and extra_params:
                query_string = urllib.parse.urlencode(extra_params)
        else:
            referer = request.headers.get("referer", "/")
            try:
                page_path, query_params, query_string = _parse_url(referer)
            except ValueError:
                page_path, query_params, query_string = "/", {}, ""

        # Find the page (supports exact and parameterised routes)
        page_func, path_params = self.app.match_route(page_path)
        if page_func is None:
            page_func = self.app._pages.get("/")  # Fallback to index

        if page_func is None:
            return JSONResponse(content={"error": "Page not found"}, status_code=404)

        # Create context and render page
        ctx = Context(request=request, app=self.app)
        ctx._current_path = page_path
        ctx._path_params = path_params
        ctx._query_string = query_string
        ctx._query_params = query_params

        try:
            component = await self._execute_page_func(page_func, ctx, page_path)
        except HTTPException as exc:
            return JSONResponse(content={"error": exc.detail}, status_code=exc.status_code)
        except Exception as exc:
            logger.error(
                "Error rendering page '%s' via /api/page: %s",
                page_path,
                exc,
                exc_info=True,
            )
            error_msg = str(exc) if self.app.debug else "Internal Server Error"
            return JSONResponse(content={"error": error_msg}, status_code=500)

        # Return sanitized component tree as JSON
        component_data = component.render() if hasattr(component, "render") else {}
        return JSONResponse(content=sanitize_json_value(component_data))

    @property
    def active_contexts(self) -> list["Context"]:
        """Get all active WebSocket contexts."""
        return list(self._websocket_contexts.values())

    def _is_origin_allowed(self, websocket: WebSocket) -> bool:
        """Validate the WebSocket handshake ``Origin`` header against CSWSH."""
        origin = websocket.headers.get("origin")
        if origin is None:
            # Non-browser clients (e.g. CLI tools, TestClient) do not send Origin;
            # apps requiring strict auth can enforce it via ws_auth_hook.
            return True

        allowed_origins = self.app.allowed_origins
        if allowed_origins is not None:
            if "*" in allowed_origins:
                return True
            norm_origin = _normalize_origin(origin)
            if norm_origin is None:
                return False
            allowed_norm = {_normalize_origin(o) for o in allowed_origins}
            allowed_norm.discard(None)
            return norm_origin in allowed_norm

        # Default: enforce same-origin matching the request Host and http/https scheme.
        norm_origin = _normalize_origin(origin)
        if norm_origin is None:
            return False
        origin_scheme, origin_netloc = norm_origin

        ws_scheme = str(websocket.scope.get("scheme", "ws")).lower()
        if ws_scheme == "wss" and origin_scheme != "https":
            return False

        host_header = websocket.headers.get("host") or websocket.url.netloc
        norm_host = _normalize_host(host_header, origin_scheme)
        if norm_host is None:
            return False

        return origin_netloc == norm_host

    async def _safe_send_json(self, websocket: WebSocket, payload: dict[str, Any]) -> bool:
        """Send JSON-sanitized payload over WebSocket, suppressing disconnect errors."""
        try:
            await websocket.send_json(sanitize_json_value(payload))
            return True
        except Exception as exc:
            logger.debug("Failed to send WebSocket message: %s", exc)
            return False

    async def _websocket_handler(self, websocket: WebSocket) -> None:
        """Handle WebSocket connections for real-time updates."""
        # 1. Validate Origin header before accepting (CSWSH protection)
        if not self._is_origin_allowed(websocket):
            logger.warning(
                "Rejected WebSocket connection from disallowed Origin: %r",
                websocket.headers.get("origin"),
            )
            await websocket.close(code=1008)
            return

        # 2. Invoke optional ws_auth_hook before accepting
        if self.app.ws_auth_hook is not None:
            try:
                auth_result = self.app.ws_auth_hook(websocket)
                if inspect.isawaitable(auth_result):
                    auth_result = await auth_result
            except Exception as exc:
                logger.warning("ws_auth_hook raised an exception: %s", exc)
                await websocket.close(code=1008)
                return
            if not auth_result:
                logger.warning("WebSocket connection rejected by ws_auth_hook")
                await websocket.close(code=1008)
                return

        await websocket.accept()

        # Create a single context for this WebSocket connection
        # This preserves state across all callback invocations
        from refast.context import Context

        ctx = Context(websocket=websocket, app=self.app)
        self._websocket_contexts[websocket] = ctx

        max_concurrent = max(1, int(self.app.max_concurrent_callbacks))
        callback_sem = asyncio.Semaphore(max_concurrent)
        max_pending_tasks = max(max_concurrent * 4, 16)
        pending_tasks: set[asyncio.Task[Any]] = set()
        rate_limiter = _TokenBucket(
            capacity=getattr(self.app, "_ws_rate_limit_burst", _DEFAULT_WS_RATE_BURST),
            refill_rate=getattr(self.app, "_ws_rate_limit_rate", _DEFAULT_WS_RATE_PER_SEC),
        )

        async def _run_bounded_callback(msg: Any) -> None:
            async with callback_sem:
                if self._websocket_contexts.get(websocket) is not ctx:
                    return
                await self._handle_websocket_message(ctx, websocket, msg)

        try:
            while True:
                raw_text = await websocket.receive_text()

                # Enforce maximum incoming WebSocket message size
                max_bytes = self.app.max_ws_message_bytes
                if max_bytes is not None and len(raw_text.encode("utf-8")) > max_bytes:
                    logger.warning(
                        "WebSocket message exceeded max_ws_message_bytes (%d); closing",
                        max_bytes,
                    )
                    await websocket.close(code=1009)
                    break

                try:
                    data = json.loads(raw_text)
                except json.JSONDecodeError as exc:
                    logger.warning("Malformed JSON over WebSocket: %s", exc)
                    await self._safe_send_json(
                        websocket,
                        {
                            "type": "validation_error",
                            "message": "Invalid JSON message",
                        },
                    )
                    continue

                try:
                    message = client_message_adapter.validate_python(data)
                except ValidationError as exc:
                    logger.warning("WebSocket message validation failed: %s", exc)
                    err_payload: dict[str, Any] = {
                        "type": "validation_error",
                        "message": "Invalid message payload",
                    }
                    if self.app.debug:
                        err_payload["details"] = exc.errors(include_url=False)
                    await self._safe_send_json(websocket, err_payload)
                    continue

                message_type = message.type

                # Handle heartbeat pings immediately without rate-limit penalty
                if message_type == "ping":
                    await self._on_ping(ctx, websocket, message)
                    continue

                # Handle store_sync immediately (it's a response to resync_store)
                # This must happen in the main loop to avoid deadlock when
                # a callback is waiting for sync response
                if message_type == "store_sync":
                    store_data = message.data
                    ctx._load_store_from_browser(store_data)
                    ctx._resolve_store_sync()
                elif message_type == "callback":
                    if not rate_limiter.consume():
                        logger.warning("WebSocket callback rate limit exceeded")
                        await self._safe_send_json(
                            websocket,
                            {
                                "type": "toast",
                                "message": "Rate limit exceeded",
                                "description": "Too many requests; please slow down.",
                                "variant": "destructive",
                                "dismissible": True,
                                "invert": False,
                            },
                        )
                        continue
                    if len(pending_tasks) >= max_pending_tasks:
                        logger.warning(
                            "WebSocket pending callback queue full (%d)",
                            len(pending_tasks),
                        )
                        await self._safe_send_json(
                            websocket,
                            {
                                "type": "toast",
                                "message": "Server busy",
                                "description": "Too many concurrent actions in progress.",
                                "variant": "destructive",
                                "dismissible": True,
                                "invert": False,
                            },
                        )
                        continue
                    # Run callbacks in a bounded task so the main loop can
                    # continue receiving messages (needed for store.sync())
                    task = asyncio.create_task(_run_bounded_callback(message))
                    pending_tasks.add(task)
                    task.add_done_callback(pending_tasks.discard)
                else:
                    # Process other messages normally
                    await self._handle_websocket_message(ctx, websocket, message)
        except WebSocketDisconnect:
            pass
        finally:
            # Always clean up context and cancel any in-flight callback tasks
            self._websocket_contexts.pop(websocket, None)
            if pending_tasks:
                tasks_to_cancel = list(pending_tasks)
                for task in tasks_to_cancel:
                    task.cancel()
                await asyncio.gather(*tasks_to_cancel, return_exceptions=True)
                pending_tasks.clear()

    async def _handle_websocket_message(
        self, ctx: "Context", websocket: WebSocket, message: Any
    ) -> None:
        """Dispatch an incoming WebSocket message to the appropriate handler."""
        message_type = message.type

        handler = self._message_dispatch.get(message_type)
        if handler is not None:
            try:
                await handler(ctx, websocket, message)
            except HTTPException as exc:
                if self.app.debug:
                    await self._safe_send_json(
                        websocket,
                        {
                            "type": "debug_event",
                            "event": {
                                "type": "Python HTTP Exception",
                                "message": f"HTTP {exc.status_code}: {exc.detail}",
                                "details": {
                                    "messageType": message_type,
                                    "statusCode": exc.status_code,
                                    "detail": exc.detail,
                                    "messageData": getattr(
                                        message, "model_dump", lambda: str(message)
                                    )(),
                                },
                            },
                        },
                    )
                if message_type in ("store_init", "navigate"):
                    from refast.components import Column, Heading, Icon, Text

                    icon_name = "alert-triangle" if 400 <= exc.status_code < 500 else "alert-circle"
                    error_component = Column(
                        class_name=(
                            "p-8 h-screen flex flex-col items-center justify-center space-y-4"
                        ),
                        align="center",
                        justify="center",
                        children=[
                            Icon(icon_name, size=48, color="#ef4444"),
                            Heading(
                                f"Error {exc.status_code}",
                                class_name="text-4xl font-bold text-destructive",
                            ),
                            Text(
                                exc.detail or "An error occurred",
                                class_name="text-lg text-muted-foreground",
                            ),
                        ],
                    )
                    component_data = (
                        error_component.render() if hasattr(error_component, "render") else {}
                    )
                    await self._safe_send_json(
                        websocket, {"type": "page_render", "component": component_data}
                    )
                elif message_type in ("callback", "event"):
                    try:
                        await ctx.show_toast(
                            message=f"Error {exc.status_code}",
                            description=str(exc.detail),
                            variant="destructive",
                        )
                    except Exception as send_err:
                        logger.debug("Failed to send HTTP error toast: %s", send_err)
            except Exception as exc:
                if isinstance(exc, ValidationError):
                    logger.warning("Validation error handling message %s: %s", message_type, exc)
                    errors = exc.errors(include_url=False)
                    error_msgs = []
                    for err in errors:
                        loc = " -> ".join(str(x) for x in err["loc"])
                        msg = err["msg"]
                        error_msgs.append(f"{loc}: {msg}" if loc else msg)

                    error_desc = (
                        "; ".join(error_msgs)
                        if self.app.debug
                        else "Invalid input provided."
                    )

                    if self.app.debug:
                        await self._safe_send_json(
                            websocket,
                            {
                                "type": "debug_event",
                                "event": {
                                    "type": "Validation Error",
                                    "message": f"Validation failed: {exc}",
                                    "details": {
                                        "messageType": message_type,
                                        "errors": errors,
                                        "messageData": getattr(
                                            message, "model_dump", lambda: str(message)
                                        )(),
                                    },
                                },
                            },
                        )

                    if message_type in ("callback", "event"):
                        try:
                            await ctx.show_toast(
                                message="Validation Error",
                                description=error_desc,
                                variant="destructive",
                            )
                        except Exception as send_err:
                            logger.debug("Failed to send validation toast: %s", send_err)
                    return

                logger.error(
                    "Unexpected error handling message %s: %s", message_type, exc, exc_info=True
                )
                if self.app.debug:
                    import traceback

                    tb = traceback.format_exc()
                    await self._safe_send_json(
                        websocket,
                        {
                            "type": "debug_event",
                            "event": {
                                "type": "Python Callback Exception",
                                "message": f"{type(exc).__name__}: {exc}",
                                "details": {
                                    "messageType": message_type,
                                    "exception": type(exc).__name__,
                                    "traceback": tb,
                                    "messageData": getattr(
                                        message, "model_dump", lambda: str(message)
                                    )(),
                                },
                            },
                        },
                    )
                if message_type in ("store_init", "navigate"):
                    from refast.components import Column, Heading, Icon, Text

                    error_component = Column(
                        class_name=(
                            "p-8 h-screen flex flex-col items-center justify-center space-y-4"
                        ),
                        align="center",
                        justify="center",
                        children=[
                            Icon("alert-circle", size=48, color="#ef4444"),
                            Heading("Error 500", class_name="text-4xl font-bold text-destructive"),
                            Text(
                                "Internal Server Error", class_name="text-lg text-muted-foreground"
                            ),
                        ],
                    )
                    component_data = (
                        error_component.render() if hasattr(error_component, "render") else {}
                    )
                    await self._safe_send_json(
                        websocket, {"type": "page_render", "component": component_data}
                    )
                elif message_type in ("callback", "event"):
                    try:
                        await ctx.show_toast(message="Internal Server Error", variant="destructive")
                    except Exception as send_err:
                        logger.debug("Failed to send internal error toast: %s", send_err)

    async def _persist_ws_session(self, ctx: "Context") -> None:
        """Persist modified WebSocket session state to the backing store.

        Destroyed sessions are never re-saved so ``ctx.session.destroy()``
        cannot be resurrected.
        """
        session = ctx._session
        if session is None or session.is_destroyed:
            return
        if session.is_modified or getattr(session, "_rotated", False):
            await session.save()

    async def _on_callback(
        self, ctx: "Context", websocket: WebSocket, message: "CallbackMessage"
    ) -> None:
        """Handle a ``callback`` message: invoke a registered Python callback."""
        callback_id = message.callback_id
        callback_data = message.data
        event_data_raw = message.event_data

        reg = ctx.get_registered_callback(callback_id)
        if reg is not None:
            token = ctx.set_event_data(event_data_raw)
            try:
                kwargs = _filter_callback_kwargs(
                    reg.func,
                    event_data_raw,
                    callback_data,
                    bound_args=reg.bound_args,
                    allowed_props=reg.allowed_props,
                )
                await _invoke_callable(reg.func, ctx, **kwargs)
                await ctx.sync_store()
            except Exception as exc:
                error_handler = reg.on_error or ctx.get_callback_error_handler(callback_id)
                if error_handler is not None:
                    safe_client_data = _filter_client_data(callback_data, reg.allowed_props)
                    combined: dict[str, Any] = {}
                    if isinstance(event_data_raw, dict):
                        combined.update(event_data_raw)
                    combined.update(safe_client_data)
                    combined.update(reg.bound_args)
                    err_kwargs = _filter_error_handler_kwargs(error_handler, combined)
                    await _invoke_callable(error_handler, ctx, exc, **err_kwargs)
                    await ctx.sync_store()
                else:
                    raise
            finally:
                ctx._reset_event_data(token)
                await self._persist_ws_session(ctx)
        elif self.app.debug:
            await self._safe_send_json(
                websocket,
                {
                    "type": "debug_event",
                    "event": {
                        "type": "Missing Python Callback",
                        "message": f"Callback ID '{callback_id}' is not registered on the backend.",
                        "details": {
                            "callbackId": callback_id,
                            "data": callback_data,
                            "eventData": event_data_raw,
                        },
                    },
                },
            )

    async def _on_store_init(
        self, ctx: "Context", websocket: WebSocket, message: "StoreInitMessage"
    ) -> None:
        """Handle a ``store_init`` message: load browser storage then render the page."""
        store_data = message.data
        ctx._load_store_from_browser(store_data)

        raw_path = message.path
        pathname, query_params, query_string = _parse_url(raw_path)
        ctx._current_path = pathname
        ctx._query_params = query_params
        ctx._query_string = query_string

        page_func, path_params = self.app.match_route(pathname)
        ctx._path_params = path_params
        if page_func is None:
            page_func = self.app._pages.get("/")
        if page_func is not None:
            ctx.clear_callbacks()
            try:
                component = await self._execute_page_func(page_func, ctx, pathname)
            finally:
                await self._persist_ws_session(ctx)
            component_data = component.render() if hasattr(component, "render") else {}
            await self._safe_send_json(
                websocket, {"type": "page_render", "component": component_data}
            )

        await self._safe_send_json(websocket, {"type": "store_ready"})

    async def _on_navigate(
        self, ctx: "Context", websocket: WebSocket, message: "NavigateMessage"
    ) -> None:
        """Handle a ``navigate`` message: render the page for the requested path."""
        raw_path = message.path
        pathname, query_params, query_string = _parse_url(raw_path)
        ctx._current_path = pathname
        ctx._query_params = query_params
        ctx._query_string = query_string

        page_func, path_params = self.app.match_route(pathname)
        ctx._path_params = path_params
        if page_func is None:
            page_func = self.app._pages.get("/")
        if page_func is not None:
            ctx.clear_callbacks()
            try:
                component = await self._execute_page_func(page_func, ctx, pathname)
            finally:
                await self._persist_ws_session(ctx)
            component_data = component.render() if hasattr(component, "render") else {}
            await self._safe_send_json(
                websocket, {"type": "page_render", "component": component_data}
            )

    async def _on_event(
        self, ctx: "Context", websocket: WebSocket, message: "EventMessage"
    ) -> None:
        """Handle a custom client ``event`` message (only for ``allow_client=True`` handlers)."""
        events = self.app.events
        try:
            if hasattr(events, "emit_client"):
                await events.emit_client(message.event_type, message.data, ctx=ctx)
            elif "from_client" in inspect.signature(events.emit).parameters:
                await events.emit(message.event_type, message.data, ctx=ctx, from_client=True)
            elif message.event_type in getattr(self.app, "_client_allowed_events", set()):
                await events.emit(message.event_type, message.data, ctx=ctx)
            else:
                logger.warning(
                    "Rejected client-emitted event %r (not registered with allow_client=True)",
                    message.event_type,
                )
        finally:
            await self._persist_ws_session(ctx)

    async def _on_subscribe(
        self, ctx: "Context", websocket: WebSocket, message: "SubscribeMessage"
    ) -> None:
        """Handle a channel ``subscribe`` message."""
        ctx._channels.add(message.channel)

    async def _on_unsubscribe(
        self, ctx: "Context", websocket: WebSocket, message: "UnsubscribeMessage"
    ) -> None:
        """Handle a channel ``unsubscribe`` message."""
        ctx._channels.discard(message.channel)

    async def _on_ping(
        self, ctx: "Context", websocket: WebSocket, message: "PingMessage"
    ) -> None:
        """Respond to a client heartbeat ``ping`` message with ``pong``."""
        await self._safe_send_json(websocket, {"type": "pong", "ts": message.ts})

    def _render_html_shell(self, component, ctx):
        """Render the HTML shell. Delegates to render_html_shell(self.app, csp_nonce=...)."""
        csp_nonce: str | None = None
        req = getattr(ctx, "request", None) if ctx is not None else None
        if req is not None:
            state = getattr(req, "state", None)
            candidate = getattr(state, "csp_nonce", None) if state is not None else None
            if isinstance(candidate, str):
                csp_nonce = candidate
            else:
                scope = getattr(req, "scope", None)
                if isinstance(scope, dict):
                    scope_state = scope.get("state")
                    if isinstance(scope_state, dict):
                        sc = scope_state.get("csp_nonce")
                        if isinstance(sc, str):
                            csp_nonce = sc
        return render_html_shell(self.app, csp_nonce=csp_nonce)

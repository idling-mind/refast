"""FastAPI router integration for Refast."""

import inspect
import logging
import re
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
)
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import ValidationError

from refast.assets import STATIC_DIR, get_static_file_version, render_html_shell
from refast.routing.callbacks import (  # noqa: F401
    _filter_callback_kwargs,
    _filter_client_data,
    _filter_error_handler_kwargs,
    _invoke_callable,
    _invoke_callback_callable,
    _invoke_error_handler,
)
from refast.routing.uploads import (  # noqa: F401
    _UNSAFE_CONTENT_TYPES,
    _UPLOAD_CHUNK_SIZE,
    _UUID_RE,
    handle_file_download,
    handle_file_upload,
)
from refast.routing.websocket import (  # noqa: F401
    _DEFAULT_WS_RATE_BURST,
    _DEFAULT_WS_RATE_PER_SEC,
    _TokenBucket,
    check_websocket_handshake,
    is_websocket_origin_allowed,
    run_websocket_message_loop,
    safe_send_json,
)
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


_IMMUTABLE_CACHE_CONTROL = "public, max-age=31536000, immutable"
_REVALIDATE_CACHE_CONTROL = "no-cache"
_HASHED_STATIC_ASSET_RE = re.compile(r"^refast-.+-[A-Za-z0-9_-]{8}\.[A-Za-z0-9]+$")
_UNHASHED_ENTRY_ASSETS = frozenset(
    {"refast-client.js", "refast-client-core.js", "refast-client.css"}
)


def _is_hashed_static_asset(filename: str) -> bool:
    """Return True if *filename* is a Vite content-hashed chunk or asset."""
    return filename not in _UNHASHED_ENTRY_ASSETS and bool(
        _HASHED_STATIC_ASSET_RE.fullmatch(filename)
    )


def _etag_matches(if_none_match: str, etag: str | None) -> bool:
    """Return True if an If-None-Match header matches the given ETag."""
    if not etag:
        return False
    for candidate in if_none_match.split(","):
        token = candidate.strip()
        if token == "*":
            return True
        if token.startswith("W/"):
            token = token[2:].strip()
        if token == etag:
            return True
    return False


def _media_type_for_suffix(suffix: str) -> str:
    """Return the MIME type for a static asset file suffix."""
    suffix = suffix.lower()
    if suffix == ".js":
        return "application/javascript"
    if suffix == ".css":
        return "text/css"
    if suffix == ".html":
        return "text/html"
    if suffix == ".json":
        return "application/json"
    if suffix == ".svg":
        return "image/svg+xml"
    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
        return f"image/{suffix[1:]}"
    return "application/octet-stream"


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
        # Dispatch table: message type -> handler coroutine method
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
        self.api_router.add_api_websocket_route("/ws", self._websocket_handler)
        self.api_router.add_api_route("/api/page", self._api_page_handler, methods=["GET"])
        self.api_router.add_api_route(
            "/static/ext/{extension_name}/{filename:path}",
            self._extension_static_handler,
            methods=["GET"],
        )
        self.api_router.add_api_route(
            "/static/{filename:path}",
            self._static_handler,
            methods=["GET"],
        )
        self.api_router.add_api_route("/api/upload", self._upload_handler, methods=["POST"])
        self.api_router.add_api_route("/api/file/{file_id}", self._file_handler, methods=["GET"])
        self.api_router.add_api_route(
            "/{path:path}",
            self._page_handler,
            methods=["GET"],
            response_class=HTMLResponse,
        )

    async def _static_handler(self, request: Request, filename: str) -> Response:
        """Serve static files with pre-compressed variants, cache headers, and ETag 304s."""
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

        suffix = resolved.suffix.lower()
        content_type = _media_type_for_suffix(suffix)

        version_param = request.query_params.get("v")
        is_immutable = _is_hashed_static_asset(filename)
        if not is_immutable and version_param and filename in _UNHASHED_ENTRY_ASSETS:
            expected_version = get_static_file_version(
                filename,
                use_cache=not self.app.debug,
                static_dir=STATIC_DIR,
            )
            is_immutable = expected_version is not None and version_param == expected_version

        headers: dict[str, str] = {
            "Cache-Control": (
                _IMMUTABLE_CACHE_CONTROL if is_immutable else _REVALIDATE_CACHE_CONTROL
            )
        }

        target_path: Path = resolved
        if suffix in (".js", ".css", ".json", ".svg", ".html"):
            headers["Vary"] = "Accept-Encoding"
            accept_encoding = request.headers.get("accept-encoding", "")
            for encoding, ext in (("br", ".br"), ("gzip", ".gz")):
                if encoding in accept_encoding:
                    compressed_path = resolved.with_suffix(resolved.suffix + ext)
                    if compressed_path.is_file():
                        target_path = compressed_path
                        headers["Content-Encoding"] = encoding
                        break

        stat_result = target_path.stat()
        response = FileResponse(
            target_path,
            media_type=content_type,
            headers=headers,
            stat_result=stat_result,
        )

        if_none_match = request.headers.get("if-none-match")
        if if_none_match and _etag_matches(if_none_match, response.headers.get("etag")):
            not_modified_headers = {
                k: v
                for k, v in response.headers.items()
                if k.lower() in ("etag", "last-modified", "cache-control", "vary")
            }
            return Response(status_code=304, headers=not_modified_headers)

        return response

    async def _extension_static_handler(self, extension_name: str, filename: str) -> Response:
        """Serve static files from extensions."""
        extension = self.app.get_extension(extension_name)
        if extension is None:
            return JSONResponse(content={"error": "Extension not found"}, status_code=404)

        file_path = extension.get_static_file_path(filename)
        if file_path is None:
            return JSONResponse(content={"error": "File not found"}, status_code=404)

        return FileResponse(file_path, media_type=_media_type_for_suffix(file_path.suffix))

    async def _upload_handler(
        self,
        request: Request,
        files: list[UploadFile] = File(...),
    ) -> JSONResponse:
        """Handle multipart file uploads with incremental streaming size checks."""
        return await handle_file_upload(self.app, files)

    async def _file_handler(self, file_id: str) -> Response:
        """Serve a stored file by ID."""
        return await handle_file_download(self.app, file_id)

    async def _page_handler(self, request: Request, path: str = "") -> HTMLResponse:
        """Handle page requests."""
        from refast.context import Context

        page_path = f"/{path}" if not path.startswith("/") else path
        if page_path != "/" and page_path.endswith("/"):
            page_path = page_path.rstrip("/")

        page_func, _path_params = self.app.match_route(page_path)
        if page_func is None:
            page_func = self.app._pages.get("/")

        if page_func is None:
            return HTMLResponse(content="<h1>404 - Page Not Found</h1>", status_code=404)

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

        page_func, path_params = self.app.match_route(page_path)
        if page_func is None:
            page_func = self.app._pages.get("/")

        if page_func is None:
            return JSONResponse(content={"error": "Page not found"}, status_code=404)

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

        component_data = component.render() if hasattr(component, "render") else {}
        return JSONResponse(content=sanitize_json_value(component_data))

    @property
    def active_contexts(self) -> list["Context"]:
        """Get all active WebSocket contexts."""
        return list(self._websocket_contexts.values())

    def _is_origin_allowed(self, websocket: WebSocket) -> bool:
        """Validate the WebSocket handshake ``Origin`` header against CSWSH."""
        return is_websocket_origin_allowed(websocket, self.app)

    async def _safe_send_json(self, websocket: WebSocket, payload: dict[str, Any]) -> bool:
        """Send JSON-sanitized payload over WebSocket, suppressing disconnect errors."""
        return await safe_send_json(websocket, payload)

    async def _websocket_handler(self, websocket: WebSocket) -> None:
        """Handle WebSocket connections for real-time updates."""
        if not await check_websocket_handshake(websocket, self.app):
            return

        from refast.context import Context

        middleware_session = Context._extract_middleware_session(None, websocket)
        session_id = middleware_session.id if middleware_session is not None else None

        async with self.app.event_stream.connection(
            websocket,
            session_id=session_id,
            skip_origin_check=True,
        ) as conn:
            ctx = Context(websocket=websocket, app=self.app, connection=conn)
            self._websocket_contexts[websocket] = ctx
            try:
                await run_websocket_message_loop(
                    websocket,
                    ctx,
                    self.app,
                    is_active=lambda: self._websocket_contexts.get(websocket) is ctx,
                    on_message=self._handle_websocket_message,
                    on_ping=self._on_ping,
                )
            finally:
                self._websocket_contexts.pop(websocket, None)

    async def _handle_websocket_message(
        self, ctx: "Context", websocket: WebSocket, message: Any
    ) -> None:
        """Dispatch an incoming WebSocket message to the appropriate handler."""
        message_type = message.type

        handler = self._message_dispatch.get(message_type)
        if handler is None:
            return

        try:
            await handler(ctx, websocket, message)
        except HTTPException as exc:
            await self._handle_ws_http_exception(ctx, websocket, message, message_type, exc)
        except Exception as exc:
            if isinstance(exc, ValidationError):
                await self._handle_ws_validation_error(ctx, websocket, message, message_type, exc)
                return
            await self._handle_ws_unexpected_error(ctx, websocket, message, message_type, exc)

    async def _handle_ws_http_exception(
        self,
        ctx: "Context",
        websocket: WebSocket,
        message: Any,
        message_type: str,
        exc: HTTPException,
    ) -> None:
        """Render or toast an ``HTTPException`` raised during WebSocket dispatch."""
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
                class_name="p-8 h-screen flex flex-col items-center justify-center space-y-4",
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

    async def _handle_ws_validation_error(
        self,
        ctx: "Context",
        websocket: WebSocket,
        message: Any,
        message_type: str,
        exc: ValidationError,
    ) -> None:
        """Report a Pydantic ``ValidationError`` raised during WebSocket dispatch."""
        logger.warning("Validation error handling message %s: %s", message_type, exc)
        errors = exc.errors(include_url=False)
        error_msgs = []
        for err in errors:
            loc = " -> ".join(str(x) for x in err["loc"])
            msg = err["msg"]
            error_msgs.append(f"{loc}: {msg}" if loc else msg)

        error_desc = (
            "; ".join(error_msgs) if self.app.debug else "Invalid input provided."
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

    async def _handle_ws_unexpected_error(
        self,
        ctx: "Context",
        websocket: WebSocket,
        message: Any,
        message_type: str,
        exc: Exception,
    ) -> None:
        """Log and notify the client about an unexpected WebSocket handler exception."""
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
                class_name="p-8 h-screen flex flex-col items-center justify-center space-y-4",
                align="center",
                justify="center",
                children=[
                    Icon("alert-circle", size=48, color="#ef4444"),
                    Heading("Error 500", class_name="text-4xl font-bold text-destructive"),
                    Text("Internal Server Error", class_name="text-lg text-muted-foreground"),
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
                await _invoke_callback_callable(reg.func, ctx, **kwargs)
                await ctx.sync_store()
            except Exception as exc:
                error_handler = reg.on_error or ctx.get_callback_error_handler(callback_id)
                if error_handler is not None:
                    await _invoke_error_handler(
                        error_handler,
                        ctx,
                        exc,
                        event_data_raw=event_data_raw,
                        callback_data=callback_data,
                        bound_args=reg.bound_args,
                        allowed_props=reg.allowed_props,
                    )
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

    async def _render_page_over_ws(
        self, ctx: "Context", websocket: WebSocket, raw_path: str
    ) -> None:
        """Resolve *raw_path*, render its page component, and push ``page_render``."""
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

    async def _on_store_init(
        self, ctx: "Context", websocket: WebSocket, message: "StoreInitMessage"
    ) -> None:
        """Handle a ``store_init`` message: load browser storage then render the page."""
        ctx._load_store_from_browser(message.data)
        await self._render_page_over_ws(ctx, websocket, message.path)
        await self._safe_send_json(websocket, {"type": "store_ready"})

    async def _on_navigate(
        self, ctx: "Context", websocket: WebSocket, message: "NavigateMessage"
    ) -> None:
        """Handle a ``navigate`` message: render the page for the requested path."""
        await self._render_page_over_ws(ctx, websocket, message.path)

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
        if ctx._connection is not None:
            ctx._connection.subscribe(message.channel)
        ctx._channels.add(message.channel)

    async def _on_unsubscribe(
        self, ctx: "Context", websocket: WebSocket, message: "UnsubscribeMessage"
    ) -> None:
        """Handle a channel ``unsubscribe`` message."""
        if ctx._connection is not None:
            ctx._connection.unsubscribe(message.channel)
        ctx._channels.discard(message.channel)

    async def _on_ping(
        self, ctx: "Context", websocket: WebSocket, message: "PingMessage"
    ) -> None:
        """Respond to a client heartbeat ``ping`` message with ``pong``."""
        await self._safe_send_json(websocket, {"type": "pong", "ts": message.ts})

    def _render_html_shell(self, component: Any, ctx: Any) -> str:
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

"""Main RefastApp class."""

import inspect
import logging
import os
import re
import secrets
import warnings
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, TypeVar

from fastapi import APIRouter, FastAPI, WebSocket

from refast.events.broadcast import BroadcastManager, PubSubBackend
from refast.events.manager import EventManager
from refast.events.stream import EventStream
from refast.router import RefastRouter
from refast.theme.theme import Theme
from refast.utils.temp_file_store import MemoryFileStore, TempFileStore

if TYPE_CHECKING:
    from refast.context import Context
    from refast.extensions import Extension
    from refast.session.stores.base import SessionStore

PageFunc = TypeVar("PageFunc", bound=Callable[..., Any])

logger = logging.getLogger(__name__)


class RefastApp:
    """
    Main Refast application class.

    Example:
        ```python
        from refast import RefastApp
        from refast.theme import rose_theme

        ui = RefastApp(
            title="My App",
            theme=rose_theme,
            favicon="/static/favicon.ico",
            custom_css=["https://fonts.googleapis.com/css2?family=Inter&display=swap"],
            custom_js=["console.log('loaded');"],
            head_tags=['<meta name="description" content="My Refast App">'],
        )

        @ui.page("/")
        def home(ctx: Context):
            return Container(Text("Hello World"))

        # Mount to FastAPI
        app.include_router(ui.router, prefix="/ui")
        ```

    Args:
        title: Application title
        theme: Theme configuration — a ``Theme`` instance, or ``None`` for defaults
        secret_key: Secret key for session encryption
        debug: Enable debug mode
        favicon: URL to a favicon (e.g. ``"/static/favicon.ico"``)
        custom_css: Additional CSS — inline snippets or URLs. URLs (starting
            with ``http`` or ``/``) are injected as ``<link>`` tags; anything
            else is wrapped in an inline ``<style>`` block.
        custom_js: Additional JavaScript — inline snippets or URLs. URLs are
            injected as ``<script src>`` tags; anything else is wrapped in
            an inline ``<script>`` block. Placed at the end of ``<body>``.
        head_tags: Raw HTML strings injected verbatim into ``<head>``
            (e.g. ``<meta>``, ``<link>``, ``<style>``).
        preloaded_features: Which lazy-loaded feature chunks should be
            preloaded at startup.
            Supported values: ``"charts"``, ``"markdown"``, ``"icons"``,
            ``"navigation"``, ``"overlay"``, ``"controls"``.
            Default ``None`` means no feature chunks are preloaded, so
            feature chunks load on demand when first used.
            Pass an explicit list (e.g. ``["charts", "icons"]``) to
            warm those chunks during startup.
        lazy_features: Which feature chunks are allowed to load on demand.
            Default ``None`` means all feature chunks are lazy-loadable.
            Pass an explicit list to keep only those features lazy; all
            other feature chunks are warmed at startup.
        preloaded_extensions: Extension names to load at startup.
            Default ``None`` means no extensions are eagerly loaded.
        lazy_extensions: Extension names that are allowed to load on demand.
            Default ``None`` means all registered extensions can load lazily.
            Extensions excluded from this list are loaded at startup.
        extensions: List of Extension instances to register
        auto_discover_extensions: Whether to auto-discover extensions via entry points
        file_store: Custom :class:`~refast.utils.temp_file_store.TempFileStore` instance.
            Defaults to an in-memory store with a 10 MiB per-file limit.
        max_upload_files: Maximum number of files accepted per upload request.
            Defaults to ``20``.
        max_upload_size: Maximum **total** upload size in bytes per request.
            ``None`` means no additional total-size cap beyond what the
            :attr:`file_store` enforces per individual file.  Defaults to
            ``None`` (rely on the store's per-file limit).
    """

    def __init__(
        self,
        title: str = "Refast App",
        theme: Theme | None = None,
        secret_key: str | None = None,
        debug: bool = False,
        favicon: str | None = None,
        custom_css: str | list[str] | None = None,
        custom_js: str | list[str] | None = None,
        head_tags: list[str] | None = None,
        preloaded_features: list[str] | None = None,
        lazy_features: list[str] | None = None,
        preloaded_extensions: list[str] | None = None,
        lazy_extensions: list[str] | None = None,
        extensions: list["Extension"] | None = None,
        auto_discover_extensions: bool = True,
        file_store: TempFileStore | None = None,
        max_upload_files: int = 20,
        max_upload_size: int | None = None,
        client_mode: str = "full",
        allowed_origins: list[str] | None = None,
        ws_auth_hook: Callable[[WebSocket], Awaitable[bool] | bool] | None = None,
        max_ws_message_bytes: int = 1_048_576,
        max_concurrent_callbacks: int = 32,
        pubsub: PubSubBackend | None = None,
    ):
        if client_mode not in ("full", "core"):
            raise ValueError("client_mode must be 'full' or 'core'")
        self.client_mode = client_mode

        self.title = title
        self.theme = theme
        self.secret_key = secret_key
        self.debug = debug
        self.favicon = favicon

        # WebSocket security and concurrency controls
        self.allowed_origins: list[str] | None = (
            list(allowed_origins) if allowed_origins is not None else None
        )
        self.ws_auth_hook = ws_auth_hook
        self.max_ws_message_bytes: int = max_ws_message_bytes
        self.max_concurrent_callbacks: int = max_concurrent_callbacks

        self.preloaded_features = preloaded_features
        self.lazy_features = lazy_features
        self.preloaded_extensions = preloaded_extensions
        self.lazy_extensions = lazy_extensions

        # Normalise custom_css / custom_js to lists
        if custom_css is None:
            self._custom_css: list[str] = []
        elif isinstance(custom_css, str):
            self._custom_css = [custom_css]
        else:
            self._custom_css = list(custom_css)

        if custom_js is None:
            self._custom_js: list[str] = []
        elif isinstance(custom_js, str):
            self._custom_js = [custom_js]
        else:
            self._custom_js = list(custom_js)

        self._head_tags: list[str] = list(head_tags) if head_tags else []

        self._pages: dict[str, Callable] = {}
        # Entries: (compiled_pattern, param_types_dict, handler)
        self._page_patterns: list[tuple[re.Pattern[str], dict[str, type], Callable]] = []
        self.events = EventManager(app=self)
        self.event_stream = EventStream(app=self, allowed_origins=self.allowed_origins)
        self.broadcaster = BroadcastManager(stream=self.event_stream, pubsub=pubsub)
        self._client_allowed_events: set[str] = set()
        self._router: RefastRouter | None = None
        self._extensions: dict[str, Extension] = {}

        # File store for upload/download support
        self.file_store: TempFileStore = file_store if file_store is not None else MemoryFileStore()
        self.max_upload_files: int = max_upload_files
        self.max_upload_size: int | None = max_upload_size

        # Auto-discover extensions via entry points
        if auto_discover_extensions:
            self._discover_extensions()

        # Register manually provided extensions
        if extensions:
            for ext in extensions:
                self.register_extension(ext)

    @property
    def router(self) -> APIRouter:
        """Get the FastAPI router for mounting."""
        if self._router is None:
            self._router = RefastRouter(self)
        return self._router.api_router

    def _warn_if_multiworker_memory_stores(
        self,
        session_store: "SessionStore | None",
    ) -> None:
        """Emit a UserWarning if in-memory stores are used when WEB_CONCURRENCY > 1."""
        raw_concurrency = os.environ.get("WEB_CONCURRENCY", "").strip()
        try:
            workers = int(raw_concurrency) if raw_concurrency else 1
        except ValueError:
            workers = 1

        if workers <= 1:
            return

        from refast.session.stores.memory import MemorySessionStore

        if session_store is not None and isinstance(session_store, MemorySessionStore):
            warnings.warn(
                f"MemorySessionStore is configured with WEB_CONCURRENCY={workers}. "
                "In-memory sessions are not shared across worker processes; "
                "use RedisSessionStore or another shared SessionStore in "
                "multi-worker deployments.",
                UserWarning,
                stacklevel=3,
            )

        if isinstance(self.file_store, MemoryFileStore):
            warnings.warn(
                f"MemoryFileStore is configured with WEB_CONCURRENCY={workers}. "
                "In-memory uploaded files are not shared across worker processes; "
                "use DiskFileStore or an external shared file store in "
                "multi-worker deployments.",
                UserWarning,
                stacklevel=3,
            )

    def mount_to(
        self,
        fastapi_app: FastAPI,
        *,
        prefix: str = "",
        enable_security: bool = True,
        enable_sessions: bool = True,
        session_store: "SessionStore | None" = None,
        security_kwargs: dict[str, Any] | None = None,
        session_kwargs: dict[str, Any] | None = None,
    ) -> FastAPI:
        """Mount this RefastApp onto an existing FastAPI application with middleware.

        Includes ``self.router`` under *prefix* and attaches pure-ASGI
        :class:`~refast.security.SecurityMiddleware` (inner) and
        :class:`~refast.session.SessionMiddleware` (outer) so that incoming
        HTTP and WebSocket connections populate ``scope["state"]["session"]``
        before CSRF and security header checks run.

        Args:
            fastapi_app: The target FastAPI instance.
            prefix: Optional URL prefix for ``include_router``.
            enable_security: Attach ``SecurityMiddleware`` (default: True).
            enable_sessions: Attach ``SessionMiddleware`` (default: True).
            session_store: Optional backing :class:`~refast.session.SessionStore`.
                Defaults to :class:`~refast.session.MemorySessionStore`.
            security_kwargs: Extra keyword arguments forwarded to ``SecurityMiddleware``.
            session_kwargs: Extra keyword arguments forwarded to ``SessionMiddleware``.

        Returns:
            The configured *fastapi_app* instance.
        """
        fastapi_app.include_router(self.router, prefix=prefix)

        sec_opts: dict[str, Any] = dict(security_kwargs) if security_kwargs else {}
        sess_opts: dict[str, Any] = dict(session_kwargs) if session_kwargs else {}

        needs_secret = (enable_security and "secret_key" not in sec_opts) or (
            enable_sessions and "secret_key" not in sess_opts
        )
        effective_secret = self.secret_key
        if needs_secret and not effective_secret:
            effective_secret = secrets.token_urlsafe(32)
            warnings.warn(
                "RefastApp has no secret_key configured; generated an ephemeral "
                "per-process secret key for SecurityMiddleware/SessionMiddleware. "
                "Sessions and CSRF tokens will not survive restarts or work across "
                "multiple workers. Pass secret_key=... to RefastApp in production.",
                UserWarning,
                stacklevel=2,
            )

        # Starlette add_middleware is LIFO: add SecurityMiddleware first (inner),
        # then SessionMiddleware second (outer) so SessionMiddleware runs BEFORE
        # SecurityMiddleware and populates scope["state"]["session"] before CSRF.
        if enable_security:
            from refast.security.csrf import CSRFConfig
            from refast.security.middleware import SecurityMiddleware

            sec_opts.setdefault("secret_key", effective_secret)
            if "allowed_origins" not in sec_opts and self.allowed_origins is not None:
                sec_opts["allowed_origins"] = list(self.allowed_origins)
            if "csrf_config" not in sec_opts and self.debug:
                sec_opts["csrf_config"] = CSRFConfig(cookie_secure=False)
            fastapi_app.add_middleware(SecurityMiddleware, **sec_opts)

        resolved_session_store: SessionStore | None = None
        if enable_sessions:
            from refast.session.middleware import SessionMiddleware
            from refast.session.stores.memory import MemorySessionStore

            if session_store is not None:
                sess_opts.setdefault("store", session_store)
            if "store" not in sess_opts or sess_opts["store"] is None:
                sess_opts["store"] = MemorySessionStore()
            resolved_session_store = sess_opts["store"]
            sess_opts.setdefault("secret_key", effective_secret)
            fastapi_app.add_middleware(SessionMiddleware, **sess_opts)

        self._warn_if_multiworker_memory_stores(resolved_session_store)
        return fastapi_app

    def create_fastapi_app(
        self,
        *,
        prefix: str = "",
        enable_security: bool = True,
        enable_sessions: bool = True,
        session_store: "SessionStore | None" = None,
        security_kwargs: dict[str, Any] | None = None,
        session_kwargs: dict[str, Any] | None = None,
        **fastapi_kwargs: Any,
    ) -> FastAPI:
        """Create a new FastAPI app with this RefastApp and its middleware mounted.

        Extra keyword arguments are forwarded to ``FastAPI(...)`` (with ``title``
        defaulting to ``self.title`` and ``debug`` defaulting to ``self.debug``).
        """
        fastapi_kwargs.setdefault("title", self.title)
        fastapi_kwargs.setdefault("debug", self.debug)
        fastapi_app = FastAPI(**fastapi_kwargs)
        return self.mount_to(
            fastapi_app,
            prefix=prefix,
            enable_security=enable_security,
            enable_sessions=enable_sessions,
            session_store=session_store,
            security_kwargs=security_kwargs,
            session_kwargs=session_kwargs,
        )

    @property
    def active_contexts(self) -> list["Context"]:
        """Get all active WebSocket contexts."""
        if self._router is None:
            return []
        return self._router.active_contexts

    @property
    def pages(self) -> dict[str, Callable]:
        """Get registered pages."""
        return self._pages.copy()

    def page(self, path: str) -> Callable[[PageFunc], PageFunc]:
        """
        Decorator to register a page.

        Args:
            path: URL path for the page

        Returns:
            Decorator function

        Example:
            ```python
            @ui.page("/dashboard")
            def dashboard(ctx: Context):
                return Container(...)
            ```
        """

        # Normalize path (leading slash, strip trailing slash except root)
        if not path.startswith("/"):
            path = f"/{path}"
        if path != "/" and path.endswith("/"):
            path = path.rstrip("/")

        # Check whether this is a parameterised path
        _PARAM_RE = re.compile(r"\{(\w+)(?::(\w+))?\}")  # noqa: N806
        if _PARAM_RE.search(path):
            # Build a regex pattern by escaping static segments individually
            # so we never call re.escape on the {name:type} tokens themselves.
            _TYPE_MAP: dict[str, type] = {"int": int, "float": float, "str": str, "uuid": str}  # noqa: N806
            _REGEX_MAP: dict[str, str] = {  # noqa: N806
                "int": r"\d+",
                "float": r"\d+(?:\.\d+)?",
                "str": r"[^/]+",
                "uuid": (
                    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
                ),
            }
            param_types: dict[str, type] = {}
            parts: list[str] = []
            last = 0
            for m in _PARAM_RE.finditer(path):
                parts.append(re.escape(path[last : m.start()]))
                name = m.group(1)
                type_str = m.group(2) or "str"
                param_types[name] = _TYPE_MAP.get(type_str, str)
                parts.append(f"(?P<{name}>{_REGEX_MAP.get(type_str, r'[^/]+')})")
                last = m.end()
            parts.append(re.escape(path[last:]))
            compiled = re.compile("^" + "".join(parts) + "$")

            def decorator(func: PageFunc, _compiled=compiled, _types=param_types) -> PageFunc:
                self._page_patterns.append((_compiled, _types, func))
                return func
        else:

            def decorator(func: PageFunc) -> PageFunc:
                self._pages[path] = func
                return func

        return decorator

    def match_route(self, path: str) -> tuple[Callable | None, dict[str, Any]]:
        """
        Find a page handler for *path* and extract any path parameters.

        Exact paths are checked first (O(1)); parameterised patterns are tried
        next in registration order.  Type coercion (int, float) is applied
        before returning.

        Returns:
            A ``(handler, path_params)`` tuple.  ``path_params`` is empty for
            exact matches.  Both values are ``None`` / ``{}`` when no route
            matches.
        """
        if path != "/" and path.endswith("/"):
            path = path.rstrip("/")

        func = self._pages.get(path)
        if func is not None:
            return func, {}

        for compiled, param_types, handler in self._page_patterns:
            m = compiled.fullmatch(path)
            if m:
                raw: dict[str, Any] = m.groupdict()
                coerced: dict[str, Any] = {}
                for k, v in raw.items():
                    target_type = param_types.get(k, str)
                    try:
                        coerced[k] = target_type(v)
                    except (ValueError, TypeError):
                        coerced[k] = v
                return handler, coerced

        return None, {}

    def on(
        self,
        event_type: str,
        on_error: Callable[..., Any] | None = None,
        *,
        allow_client: bool = False,
    ) -> Callable[[Callable], Callable]:
        """
        Decorator to register an event handler on the event manager.

        Args:
            event_type: The event type to handle (e.g., "user:click")
            on_error: Optional error handler function called if validation
                or execution fails.
            allow_client: Whether untrusted WebSocket clients may trigger this
                event via client ``event`` messages. Defaults to ``False``.

        Returns:
            Decorator function
        """
        if allow_client:
            self._client_allowed_events.add(event_type)
        if "allow_client" in inspect.signature(self.events.on).parameters:
            return self.events.on(event_type, on_error=on_error, allow_client=allow_client)
        return self.events.on(event_type, on_error=on_error)

    def on_event(
        self,
        event_type: str,
        on_error: Callable[..., Any] | None = None,
        *,
        allow_client: bool = False,
    ) -> Callable[[Callable], Callable]:
        """
        Decorator to register an event handler on the event manager.

        Args:
            event_type: The event type to handle (e.g., "user:click")
            on_error: Optional error handler function called if validation
                or execution fails.
            allow_client: Whether untrusted WebSocket clients may trigger this
                event via client ``event`` messages. Defaults to ``False``.

        Returns:
            Decorator function
        """
        return self.on(event_type, on_error=on_error, allow_client=allow_client)

    @property
    def _event_handlers(self) -> dict[str, Callable]:
        """Backward compatibility mapping of event types to first handler."""
        return {
            event_type: handlers[0]
            for event_type, handlers in self.events._handlers.items()
            if handlers
        }

    # Extension methods

    @property
    def extensions(self) -> dict[str, "Extension"]:
        """Get registered extensions."""
        return self._extensions.copy()

    def register_extension(self, extension: "Extension") -> None:
        """
        Register an extension with this app.

        Args:
            extension: The Extension instance to register.

        Raises:
            ValueError: If an extension with the same name is already registered.

        Example:
            ```python
            from refast_leaflet import LeafletExtension

            ui = RefastApp()
            ui.register_extension(LeafletExtension())
            ```
        """
        from refast.extensions import Extension

        if not isinstance(extension, Extension):
            raise TypeError(f"Expected Extension instance, got {type(extension).__name__}")

        if extension.name in self._extensions:
            raise ValueError(f"Extension '{extension.name}' is already registered")

        # Validate extension configuration (always log warnings, even when debug=False)
        errors = extension.validate()
        if errors:
            for error in errors:
                logger.warning(f"Extension validation warning: {error}")

        # Register the extension
        self._extensions[extension.name] = extension

        # Call the extension's on_register hook
        extension.on_register(self)

        logger.debug(f"Registered extension: {extension.name} v{extension.version}")

    def _discover_extensions(self) -> None:
        """
        Discover and register extensions via Python entry points.

        Extensions can register themselves using the 'refast.extensions'
        entry point group in their pyproject.toml:

            [project.entry-points."refast.extensions"]
            my_extension = "my_package:MyExtension"
        """
        try:
            from importlib.metadata import entry_points
        except ImportError:
            # Python < 3.10 fallback
            from importlib_metadata import entry_points  # type: ignore

        try:
            # Python 3.10+ style
            eps = entry_points(group="refast.extensions")
        except TypeError:
            # Python 3.9 style
            all_eps = entry_points()
            eps = all_eps.get("refast.extensions", [])

        for ep in eps:
            try:
                extension_class = ep.load()
                extension = extension_class()
                self.register_extension(extension)
                logger.debug(f"Auto-discovered extension: {ep.name}")
            except Exception as e:
                logger.warning(f"Failed to load extension '{ep.name}': {e}")

    def get_extension(self, name: str) -> "Extension | None":
        """
        Get a registered extension by name.

        Args:
            name: The extension name.

        Returns:
            The Extension instance, or None if not found.
        """
        return self._extensions.get(name)

    # ------------------------------------------------------------------
    # Theming & customisation helpers
    # ------------------------------------------------------------------

    def add_css(self, css: str) -> None:
        """
        Add a CSS snippet or URL after construction.

        URLs (starting with ``http`` or ``/``) become ``<link>`` tags;
        everything else is wrapped in an inline ``<style>`` block.

        Args:
            css: A CSS URL or inline CSS string.

        Example:
            ```python
            ui.add_css("https://fonts.googleapis.com/css2?family=Inter")
            ui.add_css("body { font-family: Inter, sans-serif; }")
            ```
        """
        self._custom_css.append(css)

    def add_js(self, js: str) -> None:
        """
        Add a JavaScript snippet or URL after construction.

        URLs (starting with ``http`` or ``/``) become ``<script src>`` tags;
        everything else is wrapped in an inline ``<script>`` block.
        Scripts are placed at the end of ``<body>``.

        Args:
            js: A JS URL or inline script string.

        Example:
            ```python
            ui.add_js("https://cdn.example.com/lib.js")
            ui.add_js("console.log('app ready');")
            ```
        """
        self._custom_js.append(js)

    def add_head_tag(self, html: str) -> None:
        """
        Add a raw HTML string to ``<head>``.

        Args:
            html: A raw HTML tag (``<meta>``, ``<link>``, etc.).

        Example:
            ```python
            ui.add_head_tag('<meta name="description" content="My app">')
            ui.add_head_tag('<link rel="preconnect" href="https://fonts.gstatic.com">')
            ```
        """
        self._head_tags.append(html)

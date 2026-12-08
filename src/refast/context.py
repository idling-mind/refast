"""Context class for request handling."""

import asyncio
import contextvars
import inspect
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Generic, Literal, TypeVar

from fastapi import Request, WebSocket

# Action types live in events.actions; re-exported here for backward compatibility
# so that ``from refast.context import Callback`` etc. continue to work.
from refast.events.actions import (  # noqa: F401
    ActionType,
    BoundJsCallback,
    Callback,
    ChainedAction,
    JsAction,
    JsCallback,
    SaveProp,
)
from refast.state import State
from refast.store import Store
from refast.utils.json_safe import sanitize_json_value
from refast.utils.url import sanitize_url

if TYPE_CHECKING:
    from refast.app import RefastApp
    from refast.components.base import Component
    from refast.events.stream import WebSocketConnection
    from refast.session.session import Session

T = TypeVar("T")

# Copy-on-write per-task event_data mapping keyed by id(ctx) so concurrent
# callback tasks on the same WebSocket Context never clobber each other.
_EVENT_DATA_VAR: contextvars.ContextVar[dict[int, Any] | None] = contextvars.ContextVar(
    "refast_event_data",
    default=None,
)


@dataclass
class RegisteredCallback:
    """Server-side registration metadata for a Python callback."""

    func: Callable[..., Any]
    bound_args: dict[str, Any] = field(default_factory=dict)
    allowed_props: list[str] | None = None
    on_error: Callable[..., Any] | None = None


class Context(Generic[T]):
    """
    Request context passed to page functions and callbacks.

    Provides access to:
    - State management
    - Session data
    - Component update methods
    - Callback creation

    Example:
        ```python
        @ui.page("/")
        def home(ctx: Context):
            count = ctx.state.get("count", 0)
            return Button(
                f"Count: {count}",
                on_click=ctx.callback(increment, amount=1)
            )

        async def increment(ctx: Context, amount: int):
            ctx.state["count"] = ctx.state.get("count", 0) + amount
            await ctx.refresh()
        ```
    """

    def __init__(
        self,
        request: Request | None = None,
        websocket: WebSocket | None = None,
        app: "RefastApp | None" = None,
        connection: "WebSocketConnection | None" = None,
    ):
        self._websocket = websocket
        self._connection = connection
        self._request = request
        if self._request is None and websocket is not None:
            scope = getattr(websocket, "scope", None)
            if isinstance(scope, dict):
                scope_type = scope.get("type")
                if scope_type in ("http", "websocket"):
                    try:
                        if scope_type == "websocket":
                            http_scope = dict(scope)
                            http_scope["type"] = "http"
                            http_scope.setdefault("method", "GET")
                        else:
                            http_scope = scope
                        self._request = Request(scope=http_scope)
                    except Exception:
                        pass
        self._app = app
        self._state: State = State()
        self._store: Store | None = None
        self._session: Session | None = self._extract_middleware_session(request, websocket)
        self._event_data: dict[str, Any] | list[Any] | Any = {}
        self._store_sync_future: asyncio.Future[None] | None = None
        self._current_path: str = "/"
        self._path_params: dict[str, Any] = {}
        self._query_params: dict[str, str] = {}
        self._query_string: str = ""
        self._callbacks: dict[str, RegisteredCallback] = {}
        self._callback_error_handlers: dict[str, Callable[..., Any]] = {}
        # Share the subscription set with WebSocketConnection when present so
        # conn.subscribe()/unsubscribe() and ctx._channels never drift out of sync.
        self._channels: set[str] = (
            connection.subscriptions if connection is not None else set()
        )

    @property
    def connection(self) -> "WebSocketConnection | None":
        """The EventStream WebSocketConnection bound to this context, if any."""
        return self._connection

    @staticmethod
    def _extract_middleware_session(
        request: Request | None,
        websocket: WebSocket | None,
    ) -> "Session | None":
        """Extract a middleware-managed Session from request/websocket state if present."""
        from refast.session.session import Session

        for carrier in (request, websocket):
            if carrier is None:
                continue
            state = getattr(carrier, "state", None)
            if state is not None:
                candidate = getattr(state, "session", None)
                if isinstance(candidate, Session):
                    return candidate
            scope = getattr(carrier, "scope", None)
            if isinstance(scope, dict):
                scope_state = scope.get("state")
                if isinstance(scope_state, dict):
                    candidate = scope_state.get("session")
                    if isinstance(candidate, Session):
                        return candidate
        return None

    async def _send_json(self, payload: dict[str, Any]) -> None:
        """Send a JSON-sanitized payload over the context's WebSocket if connected."""
        if self._websocket:
            await self._websocket.send_json(sanitize_json_value(payload))

    @property
    def request(self) -> Request | None:
        """The HTTP request or WebSocket handshake request."""
        return self._request

    @property
    def path_params(self) -> dict[str, Any]:
        """Path parameters extracted from the current URL (e.g. ``{id}`` in ``/users/{id}``)."""
        return self._path_params

    @property
    def query_params(self) -> dict[str, str]:
        """Query string parameters from the current URL (e.g. ``?q=hello&page=2``)."""
        return self._query_params

    @property
    def url(self) -> str:
        """The current URL path including query string, if any."""
        if self._query_string:
            return f"{self._current_path}?{self._query_string}"
        return self._current_path

    @property
    def event_data(self) -> dict[str, Any] | list[Any] | Any:
        """Access the event data from a callback invocation."""
        mapping = _EVENT_DATA_VAR.get()
        if mapping is not None and id(self) in mapping:
            return mapping[id(self)]
        return self._event_data

    def set_event_data(
        self, data: dict[str, Any] | list[Any] | Any
    ) -> contextvars.Token[dict[int, Any] | None]:
        """Set the event data for the current async task (called by router/event manager)."""
        current = _EVENT_DATA_VAR.get()
        updated = dict(current) if current is not None else {}
        updated[id(self)] = data
        return _EVENT_DATA_VAR.set(updated)

    @staticmethod
    def _reset_event_data(token: contextvars.Token[dict[int, Any] | None]) -> None:
        """Reset task-local event_data to its prior value."""
        _EVENT_DATA_VAR.reset(token)

    def get_callback(self, callback_id: str) -> Callable[..., Any] | None:
        """Look up a callback function registered during this connection's last page render."""
        reg = self._callbacks.get(callback_id)
        if reg is None:
            return None
        return reg.func if isinstance(reg, RegisteredCallback) else reg

    def get_registered_callback(self, callback_id: str) -> RegisteredCallback | None:
        """Look up the full server-side registration record for a callback."""
        reg = self._callbacks.get(callback_id)
        if reg is None:
            return None
        if isinstance(reg, RegisteredCallback):
            return reg
        return RegisteredCallback(
            func=reg,
            on_error=self._callback_error_handlers.get(callback_id),
        )

    def get_callback_error_handler(self, callback_id: str) -> Callable[..., Any] | None:
        """Look up an error handler registered for a callback."""
        reg = self._callbacks.get(callback_id)
        if isinstance(reg, RegisteredCallback) and reg.on_error is not None:
            return reg.on_error
        return self._callback_error_handlers.get(callback_id)

    def clear_callbacks(self) -> None:
        """Discard all callbacks from the previous render cycle."""
        self._callbacks.clear()
        self._callback_error_handlers.clear()

    @property
    def state(self) -> State:
        """Access the state object."""
        return self._state

    @property
    def store(self) -> Store:
        """
        Access browser storage (localStorage and sessionStorage).

        Use `ctx.store.local` for localStorage (persists across restarts).
        Use `ctx.store.session` for sessionStorage (persists until tab closes).

        Example:
            ```python
            # localStorage - persists across browser restarts
            theme = ctx.store.local.get("theme", "light")
            ctx.store.local.set("theme", "dark")

            # sessionStorage - persists until tab is closed
            ctx.store.session.set("wizard_step", 2)
            ```
        """
        if self._store is None:
            self._store = Store(self)
        return self._store

    @property
    def session(self) -> "Session":
        """Access the session."""
        if self._session is None:
            from refast.session.session import Session

            self._session = Session()
        return self._session

    def callback(
        self,
        func: Callable[..., Any],
        *,
        props: list[str] | None = None,
        debounce: int = 0,
        throttle: int = 0,
        stop_propagation: bool = False,
        prevent_default: bool = False,
        on_error: Callable[..., Any] | None = None,
        **bound_args: Any,
    ) -> Callback:
        """
        Create a callback that can be triggered from the frontend.

        Args:
            func: The Python function to call when the event fires.
            props: List of prop store keys to include with this callback.
                Values are passed as keyword arguments to the function.
                Supports regex patterns (e.g., "input_.*").
            debounce: Milliseconds to debounce the server call.
            throttle: Milliseconds to throttle the server call.
            on_error: Optional error handler function called if validation
                or execution fails. Signature: async def handle_error(ctx, error, **kwargs)
            **bound_args: Arguments to bind to the callback.

        Returns:
            Callback object that serializes for frontend.

        Example:
            ```python
            # Simple callback
            Button("Click", on_click=ctx.callback(handle_click))

            # With bound args
            Button("Delete", on_click=ctx.callback(handle_delete, item_id=123))

            # With prop store values
            Button(
                "Submit",
                on_click=ctx.callback(handle_submit, props=["email", "name"])
            )

            # With debounce (ms)
            Input(
                on_change=ctx.chain([
                    ctx.save_prop("search"),
                    ctx.callback(do_search, props=["search"], debounce=300),
                ])
            )
            ```
        """
        callback_id = str(uuid.uuid4())

        cb = Callback(
            id=callback_id,
            func=func,
            bound_args=bound_args,
            props=props,
            debounce=debounce,
            throttle=throttle,
            stop_propagation=stop_propagation,
            prevent_default=prevent_default,
        )

        # Register full server-pinned metadata on this context (per-connection,
        # auto-cleared on full page render) so client payloads cannot tamper with
        # bound_args or smuggle disallowed props.
        self._callbacks[callback_id] = RegisteredCallback(
            func=func,
            bound_args=dict(bound_args),
            allowed_props=list(props) if props is not None else None,
            on_error=on_error,
        )
        if on_error is not None:
            self._callback_error_handlers[callback_id] = on_error

        return cb

    def js(
        self,
        code: str,
        *,
        debounce: int = 0,
        throttle: int = 0,
        stop_propagation: bool = False,
        prevent_default: bool = False,
        **bound_args: Any,
    ) -> JsCallback:
        """
        Create a JavaScript callback that executes on the frontend.

        Unlike `callback()` which invokes a Python function via WebSocket,
        `js()` executes JavaScript code directly in the browser without
        a server roundtrip. This is useful for:

        - UI interactions that don't need server state (toggling classes, animations)
        - Calling existing JavaScript libraries or global functions
        - Performance-critical interactions that need immediate response
        - Simple client-side logic

        The JavaScript code has access to:
        - `event`: The event data object (value, checked, key, name, etc.)
        - `args`: The bound arguments passed to js()
        - `element`: The DOM element that triggered the event (if applicable)
        - `refast`: Helper object with `invoke()` to trigger Python callbacks

        Args:
            code: JavaScript code to execute
            debounce: Milliseconds to debounce execution
            throttle: Milliseconds to throttle execution
            **bound_args: Arguments available as `args` in the JS code.
                Callback objects are automatically serialized for use
                with `refast.invoke()`.

        Returns:
            JsCallback object that serializes for frontend

        Example:
            ```python
            # Simple alert
            Button("Alert", on_click=ctx.js("alert('Hello!')"))

            # Toggle dark mode
            Button(
                "Toggle Theme",
                on_click=ctx.js("document.body.classList.toggle('dark')")
            )

            # Access event value
            Input(on_change=ctx.js("console.log('Input:', event.value)"))

            # With bound arguments
            Button(
                "Delete",
                on_click=ctx.js("deleteItem(args.itemId)", item_id=123)
            )

            # Combine with callback in a chain
            Button(
                "Submit",
                on_click=ctx.chain([
                    ctx.js("showSpinner()"),
                    ctx.callback(handle_submit),
                ])
            )

            # Conditionally invoke a Python callback from JS
            Input(
                on_keydown=ctx.js(
                    \"\"\"
                    if (event.key === 'Enter') {
                        refast.invoke(args.on_submit, { value: event.value });
                    }
                    \"\"\",
                    on_submit=ctx.callback(handle_submit)
                )
            )
            ```

        Note:
            For security, avoid using user-provided strings in `code`.
            Bound arguments are properly serialized and safe to use.
        """
        return JsCallback(
            code=code,
            bound_args=bound_args,
            debounce=debounce,
            throttle=throttle,
            stop_propagation=stop_propagation,
            prevent_default=prevent_default,
        )

    def bound_js(
        self,
        target_id: str,
        method_name: str,
        *args: Any,
        debounce: int = 0,
        throttle: int = 0,
        stop_propagation: bool = False,
        prevent_default: bool = False,
        **kwargs: Any,
    ) -> BoundJsCallback:
        """
        Create a bound method callback that calls a component method on the frontend.

        Unlike `js()` which executes arbitrary JavaScript code,
        `bound_js()` calls a specific method on a component identified by its ID.
        This is useful for:

        - Calling component-specific methods (e.g., clearCanvas, undo, redo)
        - Interacting with components that expose imperative methods
        - Client-side operations without server roundtrip

        Components must expose methods by binding them to the wrapper DOM element.
        See the Component Development Guide for how to properly expose methods.

        Args:
            target_id: ID of the target component
            method_name: Name of the method to call
            *args: Positional arguments to pass to the method
            debounce: Milliseconds to debounce execution
            throttle: Milliseconds to throttle execution
            **kwargs: Keyword arguments to pass to the method

        Returns:
            BoundJsCallback object that serializes for frontend

        Example:
            ```python
            # Create a SketchCanvas with an ID
            canvas = SketchCanvas(id="my-canvas")

            # Call component methods without server roundtrip
            Button("Clear", on_click=ctx.bound_js("my-canvas", "clearCanvas"))
            Button("Undo", on_click=ctx.bound_js("my-canvas", "undo"))
            Button("Redo", on_click=ctx.bound_js("my-canvas", "redo"))

            # Call a method with positional argument
            Button(
                "Eraser On",
                on_click=ctx.bound_js("my-canvas", "eraseMode", True)
            )
            ```

        Note:
            The target component must have the method bound to its wrapper element.
            If the method or component doesn't exist, a warning will be logged.
        """
        return BoundJsCallback(
            target_id=target_id,
            method_name=method_name,
            args=args,
            kwargs=kwargs,
            debounce=debounce,
            throttle=throttle,
            stop_propagation=stop_propagation,
            prevent_default=prevent_default,
        )

    def save_prop(
        self,
        name: str | dict[str, str],
        *,
        debounce: int = 0,
        throttle: int = 0,
        stop_propagation: bool = False,
        prevent_default: bool = False,
    ) -> SaveProp:
        """
        Create a save_prop action that saves event data in the frontend prop store.

        This captures event values on the frontend without a server roundtrip.
        Stored values can later be sent to the server via ``ctx.callback(fn, props=[...])``.

        Args:
            name: Store key or mapping. Can be:
                - str: Store the event's "value" under this key
                - dict: Map event data keys to store keys
                  (e.g., {"value": "email", "name": "field_name"})
            debounce: Milliseconds to debounce the store write
            throttle: Milliseconds to throttle the store write

        Returns:
            SaveProp action that serializes for frontend

        Example:
            ```python
            # Store input value as "email" (no server call)
            Input(on_change=ctx.save_prop("email"))

            # Map multiple event data keys
            Input(on_change=ctx.save_prop({"value": "email", "name": "field"}))

            # Combine with callback in a chain
            Input(
                on_change=ctx.chain([
                    ctx.save_prop("query"),
                    ctx.callback(search, props=["query"], debounce=300),
                ])
            )
            ```
        """
        return SaveProp(
            name=name,
            debounce=debounce,
            throttle=throttle,
            stop_propagation=stop_propagation,
            prevent_default=prevent_default,
        )

    def chain(
        self,
        actions: list[Any],
        *,
        mode: str = "serial",
        stop_propagation: bool = False,
        prevent_default: bool = False,
    ) -> ChainedAction:
        """
        Compose multiple actions to fire on a single event.

        Actions are executed in order (serial) or simultaneously (parallel).
        Chains can be nested — pass another ``ctx.chain(...)`` as an action.

        Args:
            actions: List of actions. Each must be a Callback, JsCallback,
                BoundJsCallback, SaveProp, or another ChainedAction.
            mode: Execution mode:
                - "serial" (default): Each action completes before the next.
                - "parallel": All actions fire simultaneously.

        Returns:
            ChainedAction that serializes for frontend

        Raises:
            TypeError: If any action is not a valid action type.
            ValueError: If mode is not "serial" or "parallel".

        Example:
            ```python
            # Store value and call server
            Input(
                on_change=ctx.chain([
                    ctx.save_prop("search"),
                    ctx.callback(do_search, props=["search"], debounce=300),
                ])
            )

            # Mix JS and Python
            Button(
                "Submit",
                on_click=ctx.chain([
                    ctx.js("showSpinner()"),
                    ctx.callback(handle_submit, props=["email", "name"]),
                ])
            )

            # Parallel execution
            Button(
                "Save All",
                on_click=ctx.chain([
                    ctx.callback(save_draft),
                    ctx.callback(save_settings),
                ], mode="parallel")
            )

            # Nested chains
            Button(
                "Complex",
                on_click=ctx.chain([
                    ctx.js("showLoading()"),
                    ctx.chain([
                        ctx.callback(save_a),
                        ctx.callback(save_b),
                    ], mode="parallel"),
                    ctx.js("hideLoading()"),
                ])
            )
            ```
        """
        return ChainedAction(
            actions=actions,
            mode=mode,
            stop_propagation=stop_propagation,
            prevent_default=prevent_default,
        )

    async def call_js(
        self,
        code: str,
        **args: Any,
    ) -> None:
        """
        Execute JavaScript code on the frontend immediately.

        Unlike `js()` which creates a callback for event handlers,
        `call_js()` sends JavaScript to the frontend for immediate execution.
        This is useful for:

        - Triggering animations or transitions after state changes
        - Interacting with third-party JavaScript libraries
        - Scrolling, focusing, or other DOM manipulations
        - Executing custom client-side logic from a Python callback

        The JavaScript code has access to:
        - `args`: The arguments passed to call_js()
        - `refast`: Helper object with `invoke()` to trigger Python callbacks

        Args:
            code: JavaScript code to execute
            **args: Arguments available as `args` in the JS code.
                Callback objects are automatically serialized for use
                with `refast.invoke()`.

        Example:
            ```python
            async def save_complete(ctx: Context):
                # Save to database...
                ctx.state.set("saved", True)
                await ctx.refresh()

                # Trigger confetti animation
                await ctx.call_js("confetti({ particleCount: 100 })")

                # Scroll to top
                await ctx.call_js("window.scrollTo({ top: 0, behavior: 'smooth' })")

                # Focus an input
                await ctx.call_js(
                    "document.getElementById(args.inputId)?.focus()",
                    input_id="search-input"
                )
            ```

        Note:
            For security, avoid using user-provided strings in `code`.
            Arguments are properly serialized and safe to use.
        """
        if self._websocket:
            serialized_args = JsCallback._serialize_bound_args(args)
            await self._send_json(
                {
                    "type": "js_exec",
                    "code": code,
                    "args": serialized_args,
                }
            )

    async def call_bound_js(
        self,
        target_id: str,
        method_name: str,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        """
        Call a method on a component in the frontend immediately.

        Unlike `bound_js()` which creates a callback for event handlers,
        `call_bound_js()` sends a method call to the frontend for immediate execution.
        This is useful for:

        - Calling component methods after server-side processing
        - Triggering component actions in response to data changes
        - Imperatively controlling components from Python callbacks

        Args:
            target_id: ID of the target component
            method_name: Name of the method to call
            *args: Positional arguments to pass to the method
            **kwargs: Keyword arguments to pass to the method

        Example:
            ```python
            async def save_drawing(ctx: Context):
                # Export the paths from the canvas
                # (In a real app, you'd need to use a different approach
                # since exportPaths returns a Promise)
                await ctx.call_bound_js("my-canvas", "clearCanvas")

            async def load_saved_drawing(ctx: Context):
                # Load paths from database
                saved_paths = await database.get_drawing(ctx.event_data["id"])

                # Load the paths into the canvas
                await ctx.call_bound_js("my-canvas", "loadPaths", paths=saved_paths)

            async def toggle_eraser(ctx: Context):
                is_eraser = ctx.state.get("eraser_mode", False)
                ctx.state.set("eraser_mode", not is_eraser)
                await ctx.refresh()

                # Update the canvas mode (positional arg)
                await ctx.call_bound_js("my-canvas", "eraseMode", not is_eraser)

            async def draw_shape(ctx: Context):
                # Call with both positional and keyword arguments
                await ctx.call_bound_js("my-canvas", "drawShape", "circle", x=100, y=200)
            ```

        Note:
            The target component must have the method bound to its wrapper element.
            If the method or component doesn't exist, a warning will be logged.
        """
        if self._websocket:
            await self._send_json(
                {
                    "type": "bound_method_call",
                    "targetId": target_id,
                    "methodName": method_name,
                    "args": list(args),
                    "kwargs": kwargs,
                }
            )

    async def replace(self, target_id: str, component: Any) -> None:
        """Replace a component in the frontend."""
        if self._websocket:
            await self._send_json(
                {
                    "type": "update",
                    "operation": "replace",
                    "targetId": target_id,
                    "component": component.render() if hasattr(component, "render") else component,
                }
            )

    async def append(self, target_id: str, component: Any) -> None:
        """Append a component to a container."""
        if self._websocket:
            await self._send_json(
                {
                    "type": "update",
                    "operation": "append",
                    "targetId": target_id,
                    "component": component.render() if hasattr(component, "render") else component,
                }
            )

    async def prepend(self, target_id: str, component: Any) -> None:
        """Prepend a component to a container."""
        if self._websocket:
            await self._send_json(
                {
                    "type": "update",
                    "operation": "prepend",
                    "targetId": target_id,
                    "component": component.render() if hasattr(component, "render") else component,
                }
            )

    async def remove(self, target_id: str) -> None:
        """Remove a component from the frontend."""
        if self._websocket:
            await self._send_json(
                {
                    "type": "update",
                    "operation": "remove",
                    "targetId": target_id,
                }
            )

    async def update_props(self, target_id: str, props: dict[str, Any]) -> None:
        """Update props of an existing component.

        Props values that are Component instances are automatically
        serialized via their ``render()`` method.  The special key
        ``"children"`` is supported: when present, its value replaces
        the target component's children on the frontend.

        Args:
            target_id: ID of the target component.
            props: Dictionary of prop names to values.  May include
                ``"children"`` to replace children.

        Example:
            ```python
            # Clear all children
            await ctx.update_props("container", {"children": []})

            # Replace children with new components
            await ctx.update_props("container", {
                "children": [Text("Hello"), Button("Click")],
            })

            # Mix children update with regular prop updates
            await ctx.update_props("container", {
                "class_name": "p-4",
                "children": [Text("Updated")],
            })
            ```
        """
        if self._websocket:
            from refast.components.base import Component

            # Separate children from regular props
            serialized_props = {}
            children = None
            for key, value in props.items():
                if key == "children":
                    # Serialize children list
                    children = []
                    if isinstance(value, (list, tuple)):
                        for child in value:
                            if isinstance(child, Component):
                                children.append(child.render())
                            elif child is not None:
                                children.append(
                                    str(child) if not isinstance(child, (dict, str)) else child
                                )
                    elif isinstance(value, Component):
                        children = [value.render()]
                    elif value is not None:
                        children = [str(value) if not isinstance(value, (dict, str)) else value]
                elif isinstance(value, Component):
                    serialized_props[key] = value.render()
                elif isinstance(value, (list, tuple)):
                    serialized_props[key] = [
                        item.render() if isinstance(item, Component) else item for item in value
                    ]
                else:
                    serialized_props[key] = value

            message: dict[str, Any] = {
                "type": "update",
                "operation": "update_props",
                "targetId": target_id,
            }
            if serialized_props:
                message["props"] = serialized_props
            if children is not None:
                message["children"] = children

            await self._send_json(message)

    async def update_text(self, target_id: str, text: str) -> None:
        """Update the text content of a component."""
        if self._websocket:
            await self._send_json(
                {
                    "type": "update",
                    "operation": "update_children",
                    "targetId": target_id,
                    "children": [text],
                }
            )

    async def append_prop(
        self,
        target_id: str,
        prop_name: str,
        value: Any,
    ) -> None:
        """
        Append a value to a component's prop.

        For string props (like 'content' in Markdown), the value is concatenated.
        For list/array props (like 'data' in charts), the value is appended or extended.

        This is useful for streaming scenarios where you want to incrementally
        update a component without replacing the entire prop value.

        Args:
            target_id: ID of the target component
            prop_name: Name of the prop to append to
            value: Value to append (string for concatenation, any for list append)

        Example:
            ```python
            # Streaming text to a Markdown component
            async def stream_response(ctx: Context):
                await ctx.update_props("output", {"streaming": True})

                async for chunk in llm_stream():
                    await ctx.append_prop("output", "content", chunk)

                await ctx.update_props("output", {"streaming": False})

            # Appending data points to a chart
            async def add_data_point(ctx: Context):
                new_point = {"x": time.time(), "y": sensor.read()}
                await ctx.append_prop("my-chart", "data", new_point)

            # Extending chart data with multiple points
            async def add_batch_data(ctx: Context):
                new_points = [{"x": i, "y": v} for i, v in enumerate(values)]
                await ctx.append_prop("my-chart", "data", new_points)
            ```
        """
        if self._websocket:
            await self._send_json(
                {
                    "type": "update",
                    "operation": "append_prop",
                    "targetId": target_id,
                    "propName": prop_name,
                    "value": value,
                }
            )

    async def load(
        self,
        path: str,
        scroll_to: str | None = "top",
        scroll_behavior: str = "instant",
    ) -> None:
        """Load a different page.

        Sends a navigate message to update the browser URL, then renders
        the target page and sends the component tree so the client
        displays the new content without a full page reload.

        Args:
            path: The target page path (e.g. "/docs/getting-started").
            scroll_to: Where to scroll after navigation. Use ``"top"`` (default)
                to scroll to the top of the page, an element ID (e.g.
                ``"hero-section"``) to scroll that element into view, or
                ``None`` to leave the scroll position unchanged.
            scroll_behavior: The scroll animation style — ``"instant"``
                (default, no animation) or ``"smooth"``.
        """
        if self._websocket:
            await self._send_json(
                {
                    "type": "navigate",
                    "path": path,
                    "scroll_to": scroll_to,
                    "scroll_behavior": scroll_behavior,
                }
            )
            # Parse the path to separate pathname from any query string
            from urllib.parse import parse_qs, urlparse

            parsed = urlparse(path)
            pathname = parsed.path or "/"
            if pathname != "/" and pathname.endswith("/"):
                pathname = pathname.rstrip("/")
            qs = parsed.query
            self._query_string = qs
            self._query_params = {k: v[-1] for k, v in parse_qs(qs).items()} if qs else {}

            # Track the new path so ctx.refresh() targets the correct page
            self._current_path = pathname
            # Also render the target page and send its component tree
            if self._app:
                page_func, path_params = self._app.match_route(pathname)
                self._path_params = path_params
                if page_func is None:
                    page_func = self._app._pages.get("/")  # Fallback to index
                if page_func is not None:
                    self.clear_callbacks()
                    component = page_func(self)
                    if inspect.isawaitable(component):
                        component = await component
                    component_data = component.render() if hasattr(component, "render") else {}
                    await self._send_json(
                        {
                            "type": "page_render",
                            "component": component_data,
                        }
                    )

    async def redirect(self, path: str, target: str | None = None) -> None:
        """Redirect to a different page.

        Redirects the browser URL instead of rendering it using refast.

        Args:
            path: The target page path (e.g. "/docs/getting-started").
            target: The target attribute for the window (e.g. "_blank", "_parent").

        Raises:
            ValueError: If *path* uses an unsafe scheme (e.g. ``javascript:``,
                ``vbscript:``, ``data:``) or contains control characters.
        """
        safe_path = sanitize_url(path)
        if safe_path is None:
            raise ValueError(f"Unsafe redirect URL rejected: {path!r}")
        if self._websocket:
            message: dict[str, Any] = {
                "type": "navigate",
                "path": safe_path,
                "redirect": True,
            }
            if target:
                message["target"] = target
            await self._send_json(message)

    async def refresh(
        self,
        path: str | None = None,
        target_id: str | list[str] | set[str] | tuple[str] | None = None,
    ) -> None:
        """
        Refresh the current page by re-rendering it.

        This re-renders the page with the current state and sends the
        updated component tree directly via WebSocket, preserving state.

        Args:
            path: Optional path to refresh. If not provided, uses "/" as default.
            target_id: Optional ID(s) of specific components to refresh. If provided,
                       only those components and their children will be updated on the client.
                       Can be a single string ID or a sequence of string IDs.
                       This is useful for avoiding full page re-renders and preventing
                       focus loss in unrelated inputs.
        """
        if self._websocket and self._app:
            # Use the path explicitly provided, then the tracked current path, then "/"
            page_path = path or self._current_path or "/"

            # Find and render the page
            page_func, _path_params = self._app.match_route(page_path)
            if page_func is None:
                page_func = self._app._pages.get("/")  # Fallback to index

            if page_func is not None:
                if not target_id:
                    # Full page refresh replaces all mounted callbacks; clear prior ones
                    # before rendering so callbacks don't leak across refreshes.
                    self.clear_callbacks()

                # Re-render the page with current state (supports sync & async pages)
                component = page_func(self)
                if inspect.isawaitable(component):
                    component = await component

                if target_id:
                    # Partial refresh: Find and update target component(s)
                    # Lazy import to avoid circular dependencies
                    from refast.utils.component import find_components

                    if isinstance(target_id, str):
                        target_ids = {target_id}
                        is_single = True
                    else:
                        target_ids = set(target_id)
                        is_single = False

                    # Ensure component is valid before traversing
                    if hasattr(component, "render"):
                        found_map = find_components(component, target_ids)

                        if is_single:
                            single_id = next(iter(target_ids))
                            target_component = found_map.get(single_id)
                            if target_component:
                                component_data = target_component.render()
                                await self._send_json(
                                    {
                                        "type": "update",
                                        "targetId": single_id,
                                        "operation": "replace",
                                        "component": component_data,
                                    }
                                )
                        else:
                            updates = []
                            # Iterate in original order if target_id is a list/tuple
                            for tid in target_id:
                                target_component = found_map.get(tid)
                                if target_component:
                                    updates.append(
                                        {
                                            "targetId": tid,
                                            "operation": "replace",
                                            "component": target_component.render(),
                                        }
                                    )
                            if updates:
                                await self._send_json(
                                    {
                                        "type": "update",
                                        "componentUpdates": updates,
                                    }
                                )
                else:
                    # Full page refresh (default behavior)
                    component_data = component.render() if hasattr(component, "render") else {}

                    # Send the rendered component tree via WebSocket
                    await self._send_json(
                        {
                            "type": "refresh",
                            "component": component_data,
                        }
                    )

    @staticmethod
    def _normalize_toast_button(button: dict) -> dict:
        """
        Normalize an action/cancel button dict for show_toast.

        The ``callback`` key accepts any callback object returned by
        ``ctx.callback()``, ``ctx.js()``, ``ctx.chain()``, etc.
        It is serialized in-place so the frontend receives the full
        action-ref structure (``callbackId``, ``jsFunction``, ``chain``, …).

        Example::

            {"label": "Undo", "callback": ctx.callback(undo_fn)}
            {"label": "Run JS", "callback": ctx.js("alert('hi')")}
            {"label": "Multi", "callback": ctx.chain([ctx.save_prop("x"), ctx.callback(fn)])}
        """
        result = dict(button)
        if "callback" in result:
            cb = result["callback"]
            if hasattr(cb, "serialize"):
                result["callback"] = cb.serialize()
            # If it's already a plain dict, leave it as-is
        return result

    async def show_toast(
        self,
        message: str = "",
        variant: Literal[
            "default", "success", "destructive", "error", "warning", "info", "loading"
        ] = "default",
        description: str | None = None,
        duration: int | None = None,
        position: str | None = None,
        dismissible: bool = True,
        close_button: bool | None = None,
        invert: bool = False,
        action: dict | None = None,
        cancel: dict | None = None,
        toast_id: str | None = None,
        component: "Component | None" = None,
    ) -> None:
        """
        Show a toast notification using Sonner.

        Args:
            message: The main message to display
            variant: Toast variant - "default", "success", "error", "warning", "info", "loading"
            description: Optional description text below the message
            duration: Duration in milliseconds (default: 4000, use float('inf') for persistent)
            position: Override position - "top-left", "top-center", "top-right",
                     "bottom-left", "bottom-center", "bottom-right"
            dismissible: Whether the toast can be dismissed by clicking (default: True)
            close_button: Whether to show a close button
            invert: Whether to invert the colors
            action: Action button config: ``{"label": str, "callback": ctx.callback(fn)}``.
                Accepts any callback type — ``ctx.callback()``, ``ctx.js()``,
                ``ctx.chain()``, etc.
            cancel: Cancel button config.  Same form as ``action``.
            toast_id: Custom ID for the toast (useful for updating/dismissing)
            component: Optional custom component tree to render inside the toast

        Example:
            # Simple toast
            await ctx.show_toast("Hello!")

            # Success toast with description
            await ctx.show_toast(
                "Saved!",
                variant="success",
                description="Your changes have been saved."
            )

            # Toast with action button
            await ctx.show_toast(
                "File deleted",
                action={"label": "Undo", "callback": ctx.callback(undo_fn)}
            )

            # Toast with a JS callback action
            await ctx.show_toast(
                "Copied!",
                action={"label": "Open", "callback": ctx.js("window.open('/dest')")}
            )

            # Loading toast
            await ctx.show_toast("Processing...", variant="loading", toast_id="process")
            # Later, update it:
            await ctx.show_toast("Done!", variant="success", toast_id="process")
        """
        if self._websocket:
            payload: dict = {
                "type": "toast",
                "message": message,
                "variant": variant,
                "dismissible": dismissible,
                "invert": invert,
            }

            # Only include optional fields if provided
            if description is not None:
                payload["description"] = description
            if duration is not None:
                payload["duration"] = duration
            if position is not None:
                payload["position"] = position
            if close_button is not None:
                payload["close_button"] = close_button
            if action is not None:
                payload["action"] = self._normalize_toast_button(action)
            if cancel is not None:
                payload["cancel"] = self._normalize_toast_button(cancel)
            if toast_id is not None:
                payload["id"] = toast_id
            if component is not None:
                payload["component"] = component.render()

            await self._send_json(payload)

    async def show_desktop_notification(
        self,
        title: str,
        body: str | None = None,
        icon: str | None = None,
        tag: str | None = None,
        silent: bool = False,
        require_interaction: bool = False,
        on_click: Any = None,
        on_close: Any = None,
        on_permission_granted: Any = None,
        on_permission_denied: Any = None,
    ) -> None:
        """
        Show a native system-level desktop notification.

        Args:
            title: The main title text of the notification.
            body: The secondary description/body content.
            icon: URL or relative path to an icon to show in the notification.
            tag: A unique tag to prevent duplicate notifications
                (replaces existing notification with the same tag).
            silent: If True, plays no sound during alert presentation.
            require_interaction: If True, keeps the notification active
                until user clicks or dismisses it.
            on_click: Python callback to run when the notification is clicked.
            on_close: Python callback to run when the notification is dismissed or closed.
            on_permission_granted: Python callback to run when notification
                permission is granted (fires immediately if already granted).
            on_permission_denied: Python callback to run when notification
                permission is denied (fires immediately if blocked).
        """
        if self._websocket:
            payload: dict = {
                "type": "desktop_notification",
                "title": title,
                "silent": silent,
                "require_interaction": require_interaction,
            }

            # Only include optional fields if provided
            if body is not None:
                payload["body"] = body
            if icon is not None:
                payload["icon"] = icon
            if tag is not None:
                payload["tag"] = tag
            if on_click is not None:
                payload["on_click"] = (
                    on_click.serialize() if hasattr(on_click, "serialize") else on_click
                )
            if on_close is not None:
                payload["on_close"] = (
                    on_close.serialize() if hasattr(on_close, "serialize") else on_close
                )
            if on_permission_granted is not None:
                payload["on_permission_granted"] = (
                    on_permission_granted.serialize()
                    if hasattr(on_permission_granted, "serialize")
                    else on_permission_granted
                )
            if on_permission_denied is not None:
                payload["on_permission_denied"] = (
                    on_permission_denied.serialize()
                    if hasattr(on_permission_denied, "serialize")
                    else on_permission_denied
                )

            await self._send_json(payload)

    async def push_event(self, event_type: str, data: Any) -> None:
        """Push an event to the frontend."""
        if self._websocket:
            await self._send_json(
                {
                    "type": "event",
                    "eventType": event_type,
                    "data": data,
                }
            )

    async def set_theme(self, theme: Any) -> None:
        """
        Apply a new theme at runtime for the current connection, pushing CSS
        variable overrides to this client only.

        Does NOT mutate the global ``app.theme`` singleton so one user's theme
        selection never leaks to other visitors.

        Args:
            theme: A ``Theme`` instance (from ``refast.theme``).

        Example:
            ```python
            from refast.theme import rose_theme

            async def switch_to_rose(ctx: Context):
                await ctx.set_theme(rose_theme)
            ```
        """
        # Push the theme to the current client only
        if self._websocket:
            await self._send_json(
                {
                    "type": "theme_update",
                    "theme": theme.to_dict(),
                }
            )

    async def _broadcast_payload(
        self,
        payload: dict[str, Any],
        *,
        event_type: str,
        exclude_self: bool,
    ) -> int:
        """Fan out a JSON-sanitized payload via BroadcastManager/EventStream and active_contexts.

        Delegates to ``self._app.broadcaster.broadcast_raw(...)`` (which handles
        concurrent bounded delivery, slow-consumer eviction, and optional
        ``PubSubBackend`` multi-worker publishing) and also delivers to any
        ``app.active_contexts`` entries not tracked in ``event_stream`` (for
        backward compatibility with tests that patch ``active_contexts``).
        """
        if not self._app:
            return 0

        safe_payload = sanitize_json_value(payload)
        sent_count = 0
        covered_websockets: set[int] = set()

        event_stream = getattr(self._app, "event_stream", None)
        broadcaster = getattr(self._app, "broadcaster", None)

        if event_stream is not None:
            for conn in event_stream.get_all_connections():
                if conn.websocket is not None:
                    covered_websockets.add(id(conn.websocket))

        if broadcaster is not None and (
            (event_stream is not None and event_stream.connection_count > 0)
            or broadcaster.pubsub is not None
        ):
            sent_count += await broadcaster.broadcast_raw(
                safe_payload,
                event_type=event_type,
                exclude_connection_id=(
                    self._connection.id if (exclude_self and self._connection is not None) else None
                ),
                exclude_websocket=self._websocket if exclude_self else None,
            )

        # Deliver to any active_contexts not already tracked in EventStream
        extra_targets = [
            other_ctx._websocket
            for other_ctx in self._app.active_contexts
            if other_ctx._websocket is not None
            and id(other_ctx._websocket) not in covered_websockets
            and not (exclude_self and other_ctx._websocket == self._websocket)
        ]
        if extra_targets:

            async def _send(ws: WebSocket) -> bool:
                try:
                    await asyncio.wait_for(ws.send_json(safe_payload), timeout=5.0)
                    return True
                except Exception:
                    return False

            results = await asyncio.gather(*(_send(ws) for ws in extra_targets))
            sent_count += sum(1 for ok in results if ok)

        return sent_count

    async def broadcast_theme(self, theme: Any) -> int:
        """
        Broadcast a theme change to **all** connected clients.

        Does NOT mutate the global ``app.theme`` singleton.

        Args:
            theme: A ``Theme`` instance (from ``refast.theme``).

        Returns:
            Number of clients that received the update.

        Example:
            ```python
            from refast.theme import violet_theme

            async def set_global_theme(ctx: Context):
                await ctx.broadcast_theme(violet_theme)
            ```
        """
        if not self._app:
            return 0

        payload = {
            "type": "theme_update",
            "theme": theme.to_dict(),
        }
        return await self._broadcast_payload(
            payload,
            event_type="theme_update",
            exclude_self=False,
        )

    async def broadcast(self, event_type: str, data: Any) -> int:
        """
        Broadcast an event to all connected clients.

        Args:
            event_type: Type of event to broadcast
            data: Event data to send

        Returns:
            Number of clients that received the broadcast
        """
        if not self._app:
            return 0

        payload = {
            "type": "event",
            "eventType": event_type,
            "data": data,
        }
        return await self._broadcast_payload(
            payload,
            event_type=event_type,
            exclude_self=True,
        )

    async def create_file_url(
        self,
        content: bytes,
        filename: str,
        content_type: str = "application/octet-stream",
        inline: bool = False,
    ) -> str:
        """
        Store bytes in the app's file store and return a URL that serves them.

        This is a general-purpose helper.  Set *inline* to ``True`` so the
        browser displays the content (images, video, PDF) rather than
        downloading it.  When *inline* is ``False`` (the default) the browser
        treats the URL as a download.

        The URL is relative (``/api/file/<uuid>``) so it works regardless of
        the prefix the user mounted the Refast router under.

        Args:
            content: Raw bytes to store.
            filename: Suggested filename (used in ``Content-Disposition``).
            content_type: MIME type.  Defaults to ``application/octet-stream``.
            inline: ``True`` → serve with ``Content-Disposition: inline``;
                ``False`` (default) → ``Content-Disposition: attachment``.

        Returns:
            A relative URL string (e.g. ``"/api/file/some-uuid"``).

        Raises:
            RuntimeError: If the app or file store is not available.
            ValueError: If *content* exceeds the store's size limit.

        Example:
            ```python
            async def export_csv(ctx: Context):
                csv_data = generate_csv()
                url = await ctx.create_file_url(csv_data, "export.csv", "text/csv")
                await ctx.trigger_download(url, "export.csv")

            async def show_generated_image(ctx: Context):
                png_bytes = render_chart()
                url = await ctx.create_file_url(
                    png_bytes, "chart.png", "image/png", inline=True
                )
                await ctx.update_props("my-image", {"src": url})
            ```
        """
        if self._app is None:
            raise RuntimeError("Context has no associated app")
        # Strip control characters (e.g. \r, \n, \0) to prevent header injection.
        safe_filename = (
            "".join(c for c in filename if unicodedata.category(c)[0] != "C").strip() or "download"
        )
        info = await self._app.file_store.store_file(
            content, safe_filename, content_type, inline=inline
        )
        return f"/api/file/{info.id}"

    async def trigger_download(self, url: str, filename: str) -> None:
        """
        Trigger a file download in the browser without any visible UI change.

        Creates a temporary ``<a download>`` element, clicks it, and removes
        it — the standard browser download trick.  Safe to call from any
        callback, including from components with ``visible=False``.

        Args:
            url: The file URL to download.  Use :meth:`create_file_url` to
                generate a server-side URL, or pass any absolute/relative URL.
            filename: Suggested save-as filename for the browser.

        Raises:
            ValueError: If *url* uses an unsafe scheme (e.g. ``javascript:``,
                ``vbscript:``, ``data:``) or contains control characters.

        Example:
            ```python
            async def download_report(ctx: Context):
                pdf_bytes = generate_pdf()
                url = await ctx.create_file_url(pdf_bytes, "report.pdf", "application/pdf")
                await ctx.trigger_download(url, "report.pdf")

            # Trigger a download of an external URL
            async def export_handler(ctx: Context):
                await ctx.trigger_download("https://example.com/data.csv", "data.csv")
            ```
        """
        safe_url = sanitize_url(url, allow_mailto=False, allow_tel=False)
        if safe_url is None:
            raise ValueError(f"Unsafe download URL rejected: {url!r}")
        safe_filename = (
            "".join(c for c in filename if unicodedata.category(c)[0] != "C").strip() or "download"
        )
        await self.call_js(
            """
            (function() {
                var a = document.createElement('a');
                a.href = args.url;
                a.download = args.filename;
                a.style.display = 'none';
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
            })();
            """,
            url=safe_url,
            filename=safe_filename,
        )

    async def sync_store(self) -> None:
        """
        Sync any pending store updates to the browser.

        Note: Store updates are automatically synced when you modify
        values via `ctx.store.local` or `ctx.store.session`. You typically
        don't need to call this method manually.

        This method is called automatically:
        - After any store modification (set, delete, clear)
        - After callback invocations

        You may need to call this manually only in edge cases where
        the automatic sync doesn't work (e.g., no running event loop).
        """
        if self._websocket and self._store:
            updates = self._store._get_all_pending_updates()
            if updates:
                await self._send_json(
                    {
                        "type": "store_update",
                        "updates": updates,
                    }
                )

    async def _sync_store_from_browser(self, timeout: float = 2.0) -> None:
        """
        Request the browser to send its current storage state.

        This is called by store.sync() to refresh the cache with
        the latest browser values, including any JS changes.

        Args:
            timeout: Maximum time to wait for the browser response (seconds)
        """
        if not self._websocket:
            return  # No websocket, nothing to sync

        # Create a future to wait for the sync response
        loop = asyncio.get_event_loop()
        self._store_sync_future = loop.create_future()

        # Request the browser to send its current storage state
        await self._send_json({"type": "resync_store"})

        # Wait for the response with timeout
        try:
            await asyncio.wait_for(self._store_sync_future, timeout=timeout)
        except TimeoutError:
            # Log warning but don't fail - use cached values
            pass
        finally:
            self._store_sync_future = None

    def _resolve_store_sync(self) -> None:
        """
        Resolve the pending store sync future.

        Called internally when the browser sends a store_sync response.
        """
        if self._store_sync_future and not self._store_sync_future.done():
            self._store_sync_future.set_result(None)

    def _load_store_from_browser(self, data: dict[str, dict[str, str]]) -> None:
        """
        Load store data received from browser.

        Called internally when browser sends its storage state on connect.

        Args:
            data: Dictionary with "local" and "session" storage data
        """
        self.store._load_from_browser(data)

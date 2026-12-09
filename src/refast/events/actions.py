"""Action types used in Refast event handlers.

These are the serializable value objects that represent frontend actions:
Python callbacks, JavaScript code, component method calls, prop-store writes,
and composed chains of the above.

All action types with timing fields (``debounce`` / ``throttle``) inherit from
:class:`_WithTiming` which provides the shared ``_serialize_timing()`` helper.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class _WithTiming:
    """Mixin for action dataclasses that support debounce/throttle.

    Subclasses must declare ``debounce: int = 0`` and ``throttle: int = 0``
    as dataclass fields; this mixin only provides the serialization helper.
    """

    debounce: int
    throttle: int

    def _serialize_timing(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if self.debounce > 0:
            result["debounce"] = self.debounce
        if self.throttle > 0:
            result["throttle"] = self.throttle
        return result


@dataclass
class Callback(_WithTiming):
    """
    Represents a callback that can be triggered from the frontend.

    Callbacks are serializable references to Python functions that
    the frontend can invoke via WebSocket.

    The `props` parameter specifies which prop store values to include:
    - Only requested props are sent with the callback (not the entire store)
    - Values are passed as keyword arguments to the callback function

    Example:
        ```python
        # Use with ctx.save_prop to capture input and send on submit
        Input(on_change=ctx.save_prop("email"))
        Input(on_change=ctx.save_prop("name"))

        # Request specific props - they come as kwargs
        Button(on_click=ctx.callback(submit, props=["email", "name"]))

        async def submit(ctx, email: str, name: str):
            print(f"Email: {email}, Name: {name}")

        # With debounce (in milliseconds)
        Input(on_change=ctx.callback(search, debounce=300))
        ```
    """

    id: str
    func: Callable[..., Any]
    bound_args: dict[str, Any] = field(default_factory=dict)
    props: list[str] | None = None
    debounce: int = 0
    throttle: int = 0
    stop_propagation: bool = False
    prevent_default: bool = False

    def serialize(self) -> dict[str, Any]:
        """Serialize for sending to frontend."""
        result: dict[str, Any] = {
            "callbackId": self.id,
            "boundArgs": self.bound_args,
        }
        if self.props is not None:
            result["props"] = self.props
        if self.stop_propagation:
            result["stopPropagation"] = True
        if self.prevent_default:
            result["preventDefault"] = True
        result.update(self._serialize_timing())
        return result


@dataclass
class JsCallback(_WithTiming):
    """
    Represents a JavaScript function to be executed on the frontend.

    Unlike regular Callbacks which invoke Python functions via WebSocket,
    JsCallbacks execute JavaScript code directly in the browser without
    a server roundtrip.

    The JavaScript function receives an event object with the following structure:
    - For DOM events: { value, checked, name, target, ... }
    - For custom callbacks: the data passed to the callback

    Example:
        ```python
        # Simple alert
        Button("Click me", on_click=ctx.js("alert('Hello!')"))

        # Toggle a class
        Button("Toggle", on_click=ctx.js("document.body.classList.toggle('dark')"))

        # Access event data
        Input(on_change=ctx.js("console.log('Value:', event.value)"))

        # Call a global function
        Button("Save", on_click=ctx.js("window.myApp.save()"))

        # With bound arguments (keys preserve their exact Python names, e.g. args.item_id)
        Button("Delete", on_click=ctx.js("deleteItem(args.item_id)", item_id=123))
        ```

    Attributes:
        code: JavaScript code to execute
        bound_args: Arguments available as 'args' object in the JS code (keys keep Python casing)
        debounce: Milliseconds to debounce execution
        throttle: Milliseconds to throttle execution
    """

    code: str
    bound_args: dict[str, Any] = field(default_factory=dict)
    debounce: int = 0
    throttle: int = 0
    stop_propagation: bool = False
    prevent_default: bool = False

    @classmethod
    def _serialize_arg_value(
        cls,
        value: Any,
        *,
        max_depth: int = 32,
        _depth: int = 0,
        _seen: set[int] | None = None,
    ) -> Any:
        """Recursively serialize bound arg values, including nested actions in containers."""
        if _depth > max_depth:
            raise ValueError(
                f"Bound argument nesting depth exceeds maximum of {max_depth}"
            )
        if _seen is None:
            _seen = set()

        if hasattr(value, "serialize") and callable(value.serialize):
            if isinstance(value, JsCallback):
                return value._serialize_with_guard(
                    max_depth=max_depth, _depth=_depth + 1, _seen=_seen
                )
            if isinstance(value, ChainedAction):
                return value._serialize_with_guard(
                    max_depth=max_depth, _depth=_depth + 1, _ancestors=_seen
                )
            obj_id = id(value)
            if obj_id in _seen:
                raise ValueError("Circular reference detected in bound_args")
            _seen.add(obj_id)
            try:
                return value.serialize()
            finally:
                _seen.discard(obj_id)

        if isinstance(value, dict):
            obj_id = id(value)
            if obj_id in _seen:
                raise ValueError("Circular reference detected in bound_args")
            _seen.add(obj_id)
            try:
                return {
                    k: cls._serialize_arg_value(
                        v, max_depth=max_depth, _depth=_depth + 1, _seen=_seen
                    )
                    for k, v in value.items()
                }
            finally:
                _seen.discard(obj_id)

        if isinstance(value, (list, tuple)):
            obj_id = id(value)
            if obj_id in _seen:
                raise ValueError("Circular reference detected in bound_args")
            _seen.add(obj_id)
            try:
                return [
                    cls._serialize_arg_value(
                        item, max_depth=max_depth, _depth=_depth + 1, _seen=_seen
                    )
                    for item in value
                ]
            finally:
                _seen.discard(obj_id)

        return value

    @classmethod
    def _serialize_bound_args(
        cls,
        bound_args: dict[str, Any],
        *,
        max_depth: int = 32,
        _depth: int = 0,
        _seen: set[int] | None = None,
    ) -> dict[str, Any]:
        """Serialize bound args, recursively converting action objects in dicts, lists, and tuples.

        Note: Dictionary keys preserve their original casing (no snake_to_camel conversion).
        """
        if _seen is None:
            _seen = set()
        result: dict[str, Any] = {}
        for key, value in bound_args.items():
            result[key] = cls._serialize_arg_value(
                value, max_depth=max_depth, _depth=_depth, _seen=_seen
            )
        return result

    def _serialize_with_guard(
        self,
        *,
        max_depth: int = 32,
        _depth: int = 0,
        _seen: set[int] | None = None,
    ) -> dict[str, Any]:
        if _depth > max_depth:
            raise ValueError(
                f"Bound argument nesting depth exceeds maximum of {max_depth}"
            )
        if _seen is None:
            _seen = set()
        obj_id = id(self)
        if obj_id in _seen:
            raise ValueError("Circular reference detected in bound_args")
        _seen.add(obj_id)
        try:
            result: dict[str, Any] = {
                "jsFunction": self.code,
                "boundArgs": self._serialize_bound_args(
                    self.bound_args, max_depth=max_depth, _depth=_depth, _seen=_seen
                ),
            }
            if self.stop_propagation:
                result["stopPropagation"] = True
            if self.prevent_default:
                result["preventDefault"] = True
            result.update(self._serialize_timing())
            return result
        finally:
            _seen.discard(obj_id)

    def serialize(self) -> dict[str, Any]:
        """Serialize for sending to frontend."""
        return self._serialize_with_guard()


@dataclass
class JsAction:
    """
    Represents a JavaScript action to be sent to the frontend for execution.

    Used by ctx.call_js() to execute JavaScript code on the client.

    Attributes:
        code: JavaScript code to execute
        args: Arguments passed to the JavaScript code
    """

    code: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class BoundJsCallback(_WithTiming):
    """
    Represents a bound method call to be executed on a component in the frontend.

    Unlike JsCallback which executes arbitrary JavaScript code,
    BoundJsCallback calls a specific method on a component identified by its ID.
    This is useful for calling component methods without a server roundtrip.

    Example:
        ```python
        # Call clearCanvas method on a SketchCanvas component
        Button("Clear", on_click=ctx.bound_js("my-canvas", "clearCanvas"))

        # Call a method with positional arguments
        Button("Set Size", on_click=ctx.bound_js("my-canvas", "setSize", 800, 600))

        # Call a method with keyword arguments
        Button("Load", on_click=ctx.bound_js("my-canvas", "loadPaths", paths=my_paths))

        # Call a method with both positional and keyword arguments
        Button("Draw", on_click=ctx.bound_js("my-canvas", "draw", "circle", x=100, y=200))

        # Toggle eraser mode
        Button("Eraser", on_click=ctx.bound_js("my-canvas", "eraseMode", True))
        ```

    Attributes:
        target_id: ID of the target component
        method_name: Name of the method to call on the component
        args: Positional arguments to pass to the method
        kwargs: Keyword arguments to pass to the method
        debounce: Milliseconds to debounce execution
        throttle: Milliseconds to throttle execution
    """

    target_id: str
    method_name: str
    args: tuple[Any, ...] = field(default_factory=tuple)
    kwargs: dict[str, Any] = field(default_factory=dict)
    debounce: int = 0
    throttle: int = 0
    stop_propagation: bool = False
    prevent_default: bool = False

    def serialize(self) -> dict[str, Any]:
        """Serialize for sending to frontend."""
        result: dict[str, Any] = {
            "boundMethod": {
                "targetId": self.target_id,
                "methodName": self.method_name,
                "args": list(self.args),
                "kwargs": self.kwargs,
            }
        }
        if self.stop_propagation:
            result["stopPropagation"] = True
        if self.prevent_default:
            result["preventDefault"] = True
        result.update(self._serialize_timing())
        return result


@dataclass
class SaveProp(_WithTiming):
    """
    Stores event data in the frontend prop store without a server roundtrip.

    This is a first-class action that captures event values on the frontend.
    Use it to collect input values that can later be sent with a Callback
    via the ``props`` parameter.

    Args:
        name: Store key or mapping. Can be:
            - str: Store the event's "value" under this key
            - dict: Map event data keys to store keys
              (e.g., {"value": "email", "name": "field_name"})
        debounce: Milliseconds to debounce the store write
        throttle: Milliseconds to throttle the store write

    Example:
        ```python
        # Store input value as "email" in prop store
        Input(on_change=ctx.save_prop("email"))

        # Map multiple event fields to store keys
        Input(on_change=ctx.save_prop({"value": "email", "name": "field"}))

        # Combine with a callback using ctx.chain
        Input(
            on_change=ctx.chain([
                ctx.save_prop("email"),
                ctx.callback(validate_email, props=["email"]),
            ])
        )
        ```
    """

    name: str | dict[str, str]
    debounce: int = 0
    throttle: int = 0
    stop_propagation: bool = False
    prevent_default: bool = False

    def serialize(self) -> dict[str, Any]:
        """Serialize for sending to frontend."""
        result: dict[str, Any] = {"saveProp": self.name}
        if self.stop_propagation:
            result["stopPropagation"] = True
        if self.prevent_default:
            result["preventDefault"] = True
        result.update(self._serialize_timing())
        return result


@dataclass
class ChainedAction:
    """
    Composes multiple actions to fire on a single event.

    Actions are executed in order (serial) or simultaneously (parallel).
    Chains can be nested — a ChainedAction can contain other ChainedActions.

    Args:
        actions: List of actions to execute. Each must be a Callback,
            JsCallback, BoundJsCallback, SaveProp, or another ChainedAction.
        mode: Execution mode — "serial" (default) or "parallel".
            - "serial": Each action completes before the next starts.
            - "parallel": All actions fire simultaneously.

    Example:
        ```python
        # Store value AND call a server function
        Input(
            on_change=ctx.chain([
                ctx.save_prop("search"),
                ctx.callback(do_search, props=["search"], debounce=300),
            ])
        )

        # Mix JS and Python actions
        Button(
            "Submit",
            on_click=ctx.chain([
                ctx.js("showSpinner()"),
                ctx.callback(handle_submit, props=["email", "name"]),
            ])
        )

        # Nested chains with different modes
        Button(
            "Save All",
            on_click=ctx.chain([
                ctx.js("showLoading()"),
                ctx.chain([
                    ctx.callback(save_draft),
                    ctx.callback(save_settings),
                ], mode="parallel"),
            ])
        )
        ```
    """

    MAX_CHAIN_DEPTH = 32

    actions: list[Any]  # list of Callback | JsCallback | BoundJsCallback | SaveProp | ChainedAction
    mode: str = "serial"  # "serial" or "parallel"
    stop_propagation: bool = False
    prevent_default: bool = False

    def _validate_graph(self, *, max_depth: int = MAX_CHAIN_DEPTH) -> None:
        """Iteratively validate the chain graph for cycles and excessive nesting depth."""
        stack: list[tuple[ChainedAction, int, bool]] = [(self, 1, False)]
        ancestors: set[int] = set()
        while stack:
            node, depth, exiting = stack.pop()
            node_id = id(node)
            if exiting:
                ancestors.discard(node_id)
                continue
            if node_id in ancestors:
                raise ValueError("Cyclic ChainedAction graph detected")
            if depth > max_depth:
                raise ValueError(
                    f"ChainedAction nesting depth exceeds maximum of {max_depth}"
                )
            ancestors.add(node_id)
            stack.append((node, depth, True))
            for action in node.actions:
                if isinstance(action, ChainedAction):
                    stack.append((action, depth + 1, False))

    def __post_init__(self) -> None:
        """Validate actions, mode, cycle freedom, and nesting depth."""
        valid_types = (Callback, JsCallback, BoundJsCallback, SaveProp, ChainedAction)
        for i, action in enumerate(self.actions):
            if not isinstance(action, valid_types):
                raise TypeError(
                    f"Action at index {i} is {type(action).__name__}, "
                    f"expected one of: Callback, JsCallback, BoundJsCallback, "
                    f"SaveProp, ChainedAction"
                )
        if self.mode not in ("serial", "parallel"):
            raise ValueError(f"mode must be 'serial' or 'parallel', got {self.mode!r}")
        self._validate_graph(max_depth=self.MAX_CHAIN_DEPTH)

    def _serialize_with_guard(
        self,
        *,
        max_depth: int = MAX_CHAIN_DEPTH,
        _depth: int = 1,
        _ancestors: set[int] | None = None,
    ) -> dict[str, Any]:
        if _depth > max_depth:
            raise ValueError(
                f"ChainedAction nesting depth exceeds maximum of {max_depth}"
            )
        if _ancestors is None:
            _ancestors = set()
        node_id = id(self)
        if node_id in _ancestors:
            raise ValueError("Cyclic ChainedAction graph detected")
        _ancestors.add(node_id)
        try:
            serialized_actions = []
            for action in self.actions:
                if isinstance(action, ChainedAction):
                    serialized_actions.append(
                        action._serialize_with_guard(
                            max_depth=max_depth,
                            _depth=_depth + 1,
                            _ancestors=_ancestors,
                        )
                    )
                elif isinstance(action, JsCallback):
                    serialized_actions.append(
                        action._serialize_with_guard(
                            max_depth=max_depth,
                            _depth=_depth,
                            _seen=_ancestors,
                        )
                    )
                else:
                    serialized_actions.append(action.serialize())
            result: dict[str, Any] = {
                "chain": serialized_actions,
                "mode": self.mode,
            }
            if self.stop_propagation:
                result["stopPropagation"] = True
            if self.prevent_default:
                result["preventDefault"] = True
            return result
        finally:
            _ancestors.discard(node_id)

    def serialize(self, max_depth: int = MAX_CHAIN_DEPTH) -> dict[str, Any]:
        """Serialize for sending to frontend, guarding against cycles and deep nesting."""
        self._validate_graph(max_depth=max_depth)
        return self._serialize_with_guard(max_depth=max_depth)


# Union type for all action types that can be used in event handlers
ActionType = Callback | JsCallback | BoundJsCallback | SaveProp | ChainedAction

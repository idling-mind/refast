"""Event manager for routing events."""

from __future__ import annotations

import asyncio
import builtins
import inspect
import logging
import types
import typing
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, PydanticSchemaGenerationError, TypeAdapter

from refast.events.types import Event, EventHandler

if TYPE_CHECKING:
    from refast.app import RefastApp
    from refast.context import Context

logger = logging.getLogger(__name__)


@lru_cache(maxsize=512)
def _get_type_adapter(annotation: Any) -> TypeAdapter[Any]:
    """Return a cached Pydantic ``TypeAdapter`` for a hashable type annotation."""
    return TypeAdapter(annotation)


def _get_cached_type_adapter(annotation: Any) -> TypeAdapter[Any]:
    """Return a cached ``TypeAdapter`` with graceful fallback for unhashable annotations."""
    try:
        hash(annotation)
    except TypeError:
        return TypeAdapter(annotation)
    return _get_type_adapter(annotation)


def _resolve_param_annotation(
    func: Callable[..., Any],
    name: str,
    param: inspect.Parameter,
    hints: dict[str, Any],
) -> Any:
    """Resolve a single parameter annotation, handling ``from __future__ import annotations``.

    When ``typing.get_type_hints(func)`` fails globally (e.g., due to a
    ``TYPE_CHECKING``-only ``Context`` annotation on another parameter), each
    parameter annotation is evaluated individually against ``func.__globals__``
    and closure freevars.
    """
    if name in hints:
        return hints[name]
    ann = param.annotation
    if ann is inspect.Parameter.empty:
        return inspect.Parameter.empty
    if not isinstance(ann, str):
        return ann

    func_globals = getattr(func, "__globals__", None)
    globalns: dict[str, Any] = dict(func_globals) if isinstance(func_globals, dict) else {}
    # Ensure typing helpers and Event are resolvable if omitted from globals.
    globalns.setdefault("Event", Event)
    localns: dict[str, Any] = {}
    closure = getattr(func, "__closure__", None)
    code = getattr(func, "__code__", None)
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


def _unwrap_annotated_and_optional(hint: Any) -> Any:
    """Unwrap outer ``Annotated[...]`` and ``Optional[...]`` / ``T | None`` wrappers."""
    while hint is not None and not isinstance(hint, str):
        origin = typing.get_origin(hint)
        if origin is typing.Annotated:
            args = typing.get_args(hint)
            if not args:
                return None
            hint = args[0]
            continue
        if origin is typing.Union or origin is types.UnionType:
            non_none = [a for a in typing.get_args(hint) if a is not type(None)]
            if len(non_none) == 1:
                hint = non_none[0]
                continue
            return hint
        break
    return hint


def _extract_event_payload_annotation(hint: Any) -> Any:
    """Extract payload type ``T`` from ``Event[T]`` (including Optional/Annotated)."""
    unwrapped = _unwrap_annotated_and_optional(hint)
    if unwrapped is None or isinstance(unwrapped, str):
        return None
    if typing.get_origin(unwrapped) is Event:
        args = typing.get_args(unwrapped)
        if args:
            payload = args[0]
            if payload is Any or isinstance(payload, typing.TypeVar):
                return None
            return payload
    return None


def _get_handler_event_payload_annotation(func: Callable[..., Any]) -> Any:
    """Inspect a handler and return the inner payload annotation ``T`` of ``Event[T]``."""
    try:
        hints = typing.get_type_hints(func, include_extras=True)
    except Exception:
        hints = {}
        try:
            sig = inspect.signature(func)
            for name, param in sig.parameters.items():
                resolved = _resolve_param_annotation(func, name, param, hints)
                if resolved is not inspect.Parameter.empty:
                    hints[name] = resolved
        except Exception:
            pass

    for hint in hints.values():
        payload_ann = _extract_event_payload_annotation(hint)
        if payload_ann is not None:
            return payload_ann
    return None


def get_handler_event_payload_model(func: Callable[..., Any]) -> type[BaseModel] | None:
    """
    Inspect a handler function to see if its event parameter is annotated as Event[T],
    where T is a subclass of Pydantic's BaseModel.

    Supports ``from __future__ import annotations``, ``Optional[Event[M]]``,
    ``Event[M] | None``, ``Annotated[Event[M], ...]``, and ``Event[Annotated[M, ...]]``.
    """
    payload_ann = _get_handler_event_payload_annotation(func)
    if payload_ann is None:
        return None

    unwrapped_payload = _unwrap_annotated_and_optional(payload_ann)
    try:
        if isinstance(unwrapped_payload, type) and issubclass(unwrapped_payload, BaseModel):
            return unwrapped_payload
    except TypeError:
        pass
    return None


async def _invoke_callable(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Invoke an async or sync callable cleanly without blocking the event loop."""
    is_coro = inspect.iscoroutinefunction(func) or (
        not inspect.isfunction(func)
        and inspect.iscoroutinefunction(getattr(func, "__call__", None))
    )
    if is_coro:
        return await func(*args, **kwargs)
    result = await asyncio.to_thread(func, *args, **kwargs)
    if inspect.isawaitable(result):
        return await result
    return result


@dataclass
class _HandlerRegistration:
    """Internal registration entry for an event handler."""

    handler: EventHandler
    on_error: Callable[..., Any] | None = None
    allow_client: bool = False


class EventManager:
    """
    Central event manager that routes events to handlers.

    Supports:
    - Event handler registration (with ``allow_client`` access control)
    - Callback invocation
    - Event middleware
    - Error handling (sync and async)

    Example:
        ```python
        manager = EventManager()

        @manager.on("user:login")
        async def handle_login(ctx, event):
            print(f"User logged in: {event.data}")

        await manager.emit("user:login", {"user_id": 123})
        ```
    """

    def __init__(self, app: RefastApp | None = None):
        """
        Initialize the event manager.

        Args:
            app: Optional RefastApp instance
        """
        self.app = app
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)
        self._registrations: dict[str, list[_HandlerRegistration]] = defaultdict(list)
        self._middleware: list[Callable[..., Any]] = []
        self._event_error_handlers: dict[Callable[..., Any], Callable[..., Any]] = {}

    def on(
        self,
        event_type: str,
        on_error: Callable[..., Any] | None = None,
        *,
        allow_client: bool = False,
    ) -> Callable[[EventHandler], EventHandler]:
        """
        Decorator to register an event handler.

        Args:
            event_type: The event type to handle
            on_error: Optional error handler function called if validation
                or execution fails. Signature: async def handle_error(ctx, error, event)
            allow_client: Whether untrusted WebSocket clients may trigger this
                handler via ``emit_client`` / ``from_client=True``. Defaults to ``False``.

        Returns:
            Decorator function
        """

        def decorator(func: EventHandler) -> EventHandler:
            self.register_handler(
                event_type,
                func,
                on_error=on_error,
                allow_client=allow_client,
            )
            return func

        return decorator

    def register_handler(
        self,
        event_type: str,
        handler: EventHandler,
        on_error: Callable[..., Any] | None = None,
        *,
        allow_client: bool = False,
    ) -> None:
        """
        Register an event handler programmatically.

        Args:
            event_type: The event type to handle
            handler: The handler function (sync or async)
            on_error: Optional error handler function called if validation
                or execution fails.
            allow_client: Whether untrusted WebSocket clients may trigger this
                handler via ``emit_client`` / ``from_client=True``. Defaults to ``False``.
        """
        self._handlers[event_type].append(handler)
        self._registrations[event_type].append(
            _HandlerRegistration(
                handler=handler,
                on_error=on_error,
                allow_client=allow_client,
            )
        )
        if on_error is not None:
            self._event_error_handlers[handler] = on_error

    def unregister_handler(self, event_type: str, handler: EventHandler) -> None:
        """
        Remove an event handler.

        Args:
            event_type: The event type
            handler: The handler to remove
        """
        if event_type in self._handlers:
            self._handlers[event_type] = [h for h in self._handlers[event_type] if h != handler]
        if event_type in self._registrations:
            self._registrations[event_type] = [
                reg for reg in self._registrations[event_type] if reg.handler != handler
            ]

    def get_handlers(self, event_type: str) -> list[EventHandler]:
        """
        Get all handlers for an event type.

        Args:
            event_type: The event type

        Returns:
            List of handlers
        """
        return list(self._handlers.get(event_type, []))

    def add_middleware(self, middleware: Callable[..., Awaitable[Any]]) -> None:
        """
        Add middleware that runs before event handlers.

        Middleware signature: async def middleware(ctx, event, next) -> Any

        Args:
            middleware: The middleware function
        """
        self._middleware.append(middleware)

    async def emit(
        self,
        event_type: str,
        data: dict[str, Any] | None = None,
        ctx: Context | None = None,
        *,
        from_client: bool = False,
    ) -> list[Any]:
        """
        Emit an event to registered handlers.

        Args:
            event_type: The type of event
            data: Event data
            ctx: Request context
            from_client: If True, ONLY invoke handlers registered with
                ``allow_client=True``.

        Returns:
            List of results from invoked handlers
        """
        event = Event(
            type=event_type,
            data=data if data is not None else {},
            source="client" if from_client else "server",
        )

        registrations = list(self._registrations.get(event_type, []))
        if not registrations and not from_client:
            # Fallback if handlers were mutated directly in _handlers
            registrations = [
                _HandlerRegistration(
                    handler=h,
                    on_error=self._event_error_handlers.get(h),
                    allow_client=False,
                )
                for h in self._handlers.get(event_type, [])
            ]

        if from_client:
            registrations = [reg for reg in registrations if reg.allow_client]
            if not registrations:
                logger.warning(
                    "Rejected client-emitted event %r (no allow_client=True handlers)",
                    event_type,
                )
                return []

        if not registrations:
            logger.debug(f"No handlers for event: {event_type}")
            return []

        results = []
        for reg in registrations:
            try:
                result = await self._run_with_middleware(ctx, event, reg)
                results.append(result)
            except Exception as e:
                logger.error(f"Error in handler for {event_type}: {e}")
                raise

        return results

    async def emit_client(
        self,
        event_type: str,
        data: dict[str, Any] | None = None,
        ctx: Context | None = None,
    ) -> list[Any]:
        """Emit an untrusted client event, invoking only ``allow_client=True`` handlers."""
        return await self.emit(event_type, data, ctx=ctx, from_client=True)

    async def _run_with_middleware(
        self,
        ctx: Context | None,
        event: Event,
        registration: _HandlerRegistration | EventHandler,
    ) -> Any:
        """
        Run handler with middleware chain.

        Args:
            ctx: Request context
            event: The event
            registration: The handler registration (or bare handler callable)

        Returns:
            Result from the handler
        """
        if isinstance(registration, _HandlerRegistration):
            handler = registration.handler
            error_handler = registration.on_error or self._event_error_handlers.get(handler)
        else:
            handler = registration
            error_handler = self._event_error_handlers.get(handler)

        payload_annotation = _get_handler_event_payload_annotation(handler)

        async def execute_handler(c: Context | None, e: Event) -> Any:
            try:
                if payload_annotation is not None:
                    unwrapped = _unwrap_annotated_and_optional(payload_annotation)
                    is_model = False
                    try:
                        is_model = isinstance(unwrapped, type) and issubclass(
                            unwrapped, BaseModel
                        )
                    except TypeError:
                        is_model = False

                    if is_model and payload_annotation is unwrapped:
                        validated_data = unwrapped.model_validate(e.data)
                        e = replace(e, data=validated_data)
                    else:
                        try:
                            adapter = _get_cached_type_adapter(payload_annotation)
                            validated_data = adapter.validate_python(e.data)
                            e = replace(e, data=validated_data)
                        except (PydanticSchemaGenerationError, TypeError):
                            pass
                return await _invoke_callable(handler, c, e)
            except Exception as exc:
                if error_handler is not None:
                    return await _invoke_callable(error_handler, c, exc, event=e)
                raise

        if not self._middleware:
            return await execute_handler(ctx, event)

        # Build middleware chain
        chain = execute_handler
        for middleware in reversed(self._middleware):
            chain = self._wrap_middleware(middleware, chain)

        return await chain(ctx, event)

    def _wrap_middleware(
        self,
        middleware: Callable[..., Awaitable[Any]],
        next_handler: Callable[..., Awaitable[Any]],
    ) -> Callable[..., Awaitable[Any]]:
        """
        Wrap a middleware function.

        Args:
            middleware: The middleware function
            next_handler: The next handler in the chain

        Returns:
            Wrapped function
        """

        async def wrapped(ctx: Context | None, event: Event) -> Any:
            result = middleware(ctx, event, next_handler)
            if inspect.isawaitable(result):
                return await result
            return result

        return wrapped

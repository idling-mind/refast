"""Callback argument filtering, cached Pydantic validation, and invocation helpers."""

from __future__ import annotations

import asyncio
import builtins
import inspect
import re
import typing
from collections.abc import Callable
from functools import lru_cache
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, PydanticSchemaGenerationError, TypeAdapter

if TYPE_CHECKING:
    from refast.context import Context


@lru_cache(maxsize=512)
def _get_type_adapter(annotation: Any) -> TypeAdapter[Any]:
    """Return a cached Pydantic ``TypeAdapter`` for a hashable type annotation."""
    return TypeAdapter(annotation)


def get_cached_type_adapter(annotation: Any) -> TypeAdapter[Any]:
    """Return a cached ``TypeAdapter`` with graceful fallback for unhashable annotations."""
    try:
        hash(annotation)
    except TypeError:
        return TypeAdapter(annotation)
    return _get_type_adapter(annotation)


def validate_with_cached_adapter(annotation: Any, value: Any) -> Any:
    """Validate *value* against *annotation* using the cached ``TypeAdapter``."""
    adapter = get_cached_type_adapter(annotation)
    return adapter.validate_python(value)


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
    """Validate *value* against *annotation* via a cached Pydantic ``TypeAdapter``."""
    if annotation is inspect.Parameter.empty or annotation is Any or isinstance(annotation, str):
        return value
    try:
        adapter = get_cached_type_adapter(annotation)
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
    Validates all typed parameters using cached Pydantic ``TypeAdapter``s
    (including primitives, generics, unions, and ``BaseModel`` subclasses).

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


async def _invoke_callback_callable(
    func: Callable[..., Any], *args: Any, **kwargs: Any
) -> Any:
    """Invoke either an ``async def`` or synchronous ``def`` callable cleanly."""
    if inspect.iscoroutinefunction(func) or inspect.iscoroutinefunction(
        getattr(func, "__call__", None)
    ):
        return await func(*args, **kwargs)
    result = await asyncio.to_thread(func, *args, **kwargs)
    if inspect.isawaitable(result):
        result = await result
    return result


# Backward-compatible alias
_invoke_callable = _invoke_callback_callable


async def _invoke_error_handler(
    error_handler: Callable[..., Any],
    ctx: Context,
    exc: Exception,
    *,
    event_data_raw: dict[str, Any] | Any,
    callback_data: dict[str, Any],
    bound_args: dict[str, Any],
    allowed_props: list[str] | None,
) -> Any:
    """Build safe kwargs and invoke a callback's ``on_error`` handler."""
    safe_client_data = _filter_client_data(callback_data, allowed_props)
    combined: dict[str, Any] = {}
    if isinstance(event_data_raw, dict):
        combined.update(event_data_raw)
    combined.update(safe_client_data)
    combined.update(bound_args)
    err_kwargs = _filter_error_handler_kwargs(error_handler, combined)
    return await _invoke_callback_callable(error_handler, ctx, exc, **err_kwargs)

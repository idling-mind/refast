"""JSON-safe recursive value sanitization."""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any


def sanitize_json_value(obj: Any, *, max_depth: int = 128) -> Any:
    """Recursively sanitize a Python value for strict RFC 8259 JSON serialization.

    Replaces non-finite floats (``NaN``, ``+Inf``, ``-Inf``) and non-finite
    :class:`~decimal.Decimal` values with ``None`` so that ``JSONResponse`` and
    ``WebSocket.send_json`` never fail with ``ValueError`` or emit invalid JSON
    tokens that break browser ``JSON.parse()``.

    Protects against circular references and excessively deep object graphs
    using cycle tracking (allowing non-cyclic DAG shared references) and a
    maximum recursion depth guard.

    Args:
        obj: The Python object to sanitize.
        max_depth: Maximum nesting depth before truncating to ``None``.

    Returns:
        A JSON-safe copy (or original immutable primitive).
    """
    seen: set[int] = set()
    return _sanitize(obj, 0, max_depth, seen)


def _sanitize(val: Any, depth: int, max_depth: int, seen: set[int]) -> Any:
    if val is None or isinstance(val, (str, bool, int)):
        return val

    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None
        return val

    if isinstance(val, Decimal):
        if val.is_nan() or val.is_infinite():
            return None
        return val

    if depth >= max_depth:
        return None

    if isinstance(val, dict):
        obj_id = id(val)
        if obj_id in seen:
            return None
        seen.add(obj_id)
        try:
            return {k: _sanitize(v, depth + 1, max_depth, seen) for k, v in val.items()}
        finally:
            seen.discard(obj_id)

    if isinstance(val, list):
        obj_id = id(val)
        if obj_id in seen:
            return None
        seen.add(obj_id)
        try:
            return [_sanitize(item, depth + 1, max_depth, seen) for item in val]
        finally:
            seen.discard(obj_id)

    if isinstance(val, tuple):
        obj_id = id(val)
        if obj_id in seen:
            return None
        seen.add(obj_id)
        try:
            return tuple(_sanitize(item, depth + 1, max_depth, seen) for item in val)
        finally:
            seen.discard(obj_id)

    return val

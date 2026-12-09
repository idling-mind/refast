"""State management for Refast."""

import asyncio
import copy
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")

_INTERNAL_ATTRS = frozenset({"_data", "_model_class", "_lock"})


class State(Generic[T]):
    """
    State container with optional Pydantic type validation, attribute access,
    deep-copy isolation, and async concurrency locking.

    Can be used with a Pydantic model for typed state:

    Example:
        ```python
        class AppState(BaseModel):
            count: int = 0
            user: str | None = None

        @ui.page("/")
        def home(ctx: Context[AppState]):
            ctx.state.count += 1
            return Text(f"Count: {ctx.state.count}")
        ```

    Or as a simple dict:
        ```python
        ctx.state["count"] = 0
        ```

    For concurrent async callbacks modifying shared state:
        ```python
        async with ctx.state.lock():
            ctx.state.count += 1
        ```
    """

    def __init__(self, initial: T | dict[str, Any] | None = None):
        if isinstance(initial, BaseModel):
            data: dict[str, Any] = copy.deepcopy(initial.model_dump())
            model_class: type[BaseModel] | None = type(initial)
        elif isinstance(initial, dict):
            data = copy.deepcopy(initial)
            model_class = None
        else:
            data = {}
            model_class = None

        object.__setattr__(self, "_data", data)
        object.__setattr__(self, "_model_class", model_class)
        object.__setattr__(self, "_lock", asyncio.Lock())

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(f"'{type(self).__name__}' object has no attribute {name!r}")
        data: dict[str, Any] = object.__getattribute__(self, "_data")
        if name in data:
            return data[name]
        raise AttributeError(f"'{type(self).__name__}' object has no attribute {name!r}")

    def __setattr__(self, name: str, value: Any) -> None:
        if name in _INTERNAL_ATTRS or name.startswith("_"):
            object.__setattr__(self, name, value)
            return
        if hasattr(type(self), name):
            raise AttributeError(
                f"Cannot overwrite {type(self).__name__} attribute {name!r}; "
                f"use bracket notation state[{name!r}] instead"
            )
        object.__getattribute__(self, "_data")[name] = value

    def __delattr__(self, name: str) -> None:
        if name in _INTERNAL_ATTRS or name.startswith("_"):
            object.__delattr__(self, name)
            return
        data: dict[str, Any] = object.__getattribute__(self, "_data")
        if name in data:
            del data[name]
            return
        raise AttributeError(f"'{type(self).__name__}' object has no attribute {name!r}")

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self._data[key] = value

    def __delitem__(self, key: str) -> None:
        del self._data[key]

    def __contains__(self, key: str) -> bool:
        return key in self._data

    def __len__(self) -> int:
        return len(self._data)

    def get(self, key: str, default: Any = None) -> Any:
        """Get a value with optional default."""
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """Set a value."""
        self._data[key] = value

    def update(self, data: dict[str, Any]) -> None:
        """Update multiple values."""
        self._data.update(data)

    def pop(self, key: str, *args: Any) -> Any:
        """Remove specified key and return the corresponding value."""
        return self._data.pop(key, *args)

    def clear(self) -> None:
        """Remove all keys from state."""
        self._data.clear()

    def keys(self) -> list[str]:
        """Return all state keys."""
        return list(self._data.keys())

    def values(self) -> list[Any]:
        """Return all state values."""
        return list(self._data.values())

    def items(self) -> list[tuple[str, Any]]:
        """Return all state items."""
        return list(self._data.items())

    def to_dict(self) -> dict[str, Any]:
        """Convert to a deep-copied dictionary."""
        return copy.deepcopy(self._data)

    def lock(self) -> asyncio.Lock:
        """Return the state's asyncio.Lock for ``async with state.lock():``."""
        return self._lock

    @asynccontextmanager
    async def atomic(self) -> AsyncIterator["State[T]"]:
        """Acquire the state lock as an async context manager yielding self."""
        async with self._lock:
            yield self

    def validate(self) -> bool:
        """Validate against the model if one was provided."""
        if self._model_class:
            try:
                self._model_class(**self._data)
                return True
            except Exception:
                return False
        return True

    def __repr__(self) -> str:
        return f"State({self._data!r})"

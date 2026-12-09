"""Tests for State class."""

import asyncio

import pytest
from pydantic import BaseModel

from refast.state import State


class TestStateBasic:
    """Tests for basic State operations."""

    def test_state_creation(self):
        """Test State can be created."""
        state = State()
        assert state is not None

    def test_state_empty_by_default(self):
        """Test State is empty by default."""
        state = State()
        assert state.to_dict() == {}

    def test_state_with_initial_dict(self):
        """Test State with initial dictionary."""
        state = State({"count": 0, "name": "test"})
        assert state["count"] == 0
        assert state["name"] == "test"


class TestStateDictOperations:
    """Tests for dict-like State operations."""

    def test_state_setitem(self):
        """Test State __setitem__."""
        state = State()
        state["count"] = 0
        assert state["count"] == 0

    def test_state_getitem(self):
        """Test State __getitem__."""
        state = State({"key": "value"})
        assert state["key"] == "value"

    def test_state_getitem_keyerror(self):
        """Test State __getitem__ raises KeyError for missing key."""
        state = State()
        with pytest.raises(KeyError):
            _ = state["missing"]

    def test_state_contains(self):
        """Test State __contains__."""
        state = State({"key": "value"})
        assert "key" in state
        assert "missing" not in state

    def test_state_get_with_default(self):
        """Test State get() with default."""
        state = State()
        assert state.get("missing", 42) == 42

    def test_state_get_without_default(self):
        """Test State get() without default returns None."""
        state = State()
        assert state.get("missing") is None

    def test_state_get_existing(self):
        """Test State get() for existing key."""
        state = State({"key": "value"})
        assert state.get("key") == "value"

    def test_state_set(self):
        """Test State set() method."""
        state = State()
        state.set("key", "value")
        assert state["key"] == "value"

    def test_state_update(self):
        """Test State update() method."""
        state = State({"a": 1})
        state.update({"b": 2, "c": 3})
        assert state["a"] == 1
        assert state["b"] == 2
        assert state["c"] == 3

    def test_state_to_dict(self):
        """Test State to_dict() returns copy."""
        state = State({"a": 1, "b": 2})
        d = state.to_dict()
        assert d == {"a": 1, "b": 2}

        # Modifying the copy shouldn't affect the state
        d["c"] = 3
        assert "c" not in state

    def test_state_pop(self):
        """Test State pop() method."""
        state = State({"a": 1, "b": 2})

        # Test basic popping of existing key
        val = state.pop("a")
        assert val == 1
        assert "a" not in state

        # Test popping with default for non-existing key
        val_default = state.pop("missing", 42)
        assert val_default == 42

        # Test popping without default for non-existing key raises KeyError
        with pytest.raises(KeyError):
            state.pop("missing")


class TestStateWithPydantic:
    """Tests for State with Pydantic models."""

    def test_state_with_pydantic_model(self):
        """Test State with Pydantic model."""

        class AppState(BaseModel):
            count: int = 0
            name: str = ""

        state = State(AppState())
        assert state["count"] == 0
        assert state["name"] == ""

    def test_state_pydantic_model_values(self):
        """Test State with Pydantic model custom values."""

        class AppState(BaseModel):
            count: int = 0
            name: str = ""

        state = State(AppState(count=5, name="test"))
        assert state["count"] == 5
        assert state["name"] == "test"

    def test_state_pydantic_model_mutable(self):
        """Test State from Pydantic model is mutable."""

        class AppState(BaseModel):
            count: int = 0

        state = State(AppState())
        state["count"] = 10
        assert state["count"] == 10

    def test_state_validate_success(self):
        """Test State validate() with valid data."""

        class AppState(BaseModel):
            count: int = 0

        state = State(AppState())
        state["count"] = 5
        assert state.validate() is True

    def test_state_validate_failure(self):
        """Test State validate() with invalid data."""

        class AppState(BaseModel):
            count: int = 0

        state = State(AppState())
        state["count"] = "not an int"
        assert state.validate() is False

    def test_state_validate_without_model(self):
        """Test State validate() without model always returns True."""
        state = State({"anything": "goes"})
        assert state.validate() is True

    def test_state_validate_empty(self):
        """Test State validate() on empty state."""
        state = State()
        assert state.validate() is True


class TestStateInitialCopy:
    """Tests for State initial value copying."""

    def test_state_copies_initial_dict(self):
        """Test State copies initial dict."""
        initial = {"a": 1}
        state = State(initial)

        # Modifying original shouldn't affect state
        initial["b"] = 2
        assert "b" not in state

    def test_state_none_initial(self):
        """Test State with None initial."""
        state = State(None)
        assert state.to_dict() == {}

    def test_state_deep_copies_nested_initial_and_to_dict(self):
        """Nested mutable objects in initial dict and to_dict() must not alias state."""
        initial = {"nested": {"items": [1, 2]}}
        state = State(initial)

        initial["nested"]["items"].append(999)
        assert state["nested"]["items"] == [1, 2]

        snapshot = state.to_dict()
        snapshot["nested"]["items"].append(888)
        assert state["nested"]["items"] == [1, 2]


class TestStateAttributeAccess:
    """Tests for attribute-style access on State."""

    def test_attribute_read_write_and_increment(self):
        """ctx.state.count += 1 works as documented."""

        class AppState(BaseModel):
            count: int = 0
            user: str | None = None

        state = State(AppState())
        assert state.count == 0
        state.count += 1
        assert state.count == 1
        assert state["count"] == 1

        state.user = "Alice"
        assert state.user == "Alice"
        assert state.get("user") == "Alice"

    def test_attribute_delete(self):
        """del state.key removes key from state data."""
        state = State({"foo": "bar"})
        del state.foo
        assert "foo" not in state
        with pytest.raises(AttributeError):
            del state.foo

    def test_missing_attribute_raises_attribute_error(self):
        """Accessing an unknown attribute raises AttributeError."""
        state = State({"a": 1})
        with pytest.raises(AttributeError):
            _ = state.missing

    def test_cannot_shadow_methods_via_setattr(self):
        """Setting an attribute with the same name as a State method raises AttributeError."""
        state = State()
        with pytest.raises(AttributeError):
            state.get = "shadow"  # type: ignore[method-assign]
        # Bracket notation still works for keys named "get"
        state["get"] = "allowed"
        assert state["get"] == "allowed"
        assert callable(state.get)

    def test_private_dunder_attrs_do_not_hit_data(self):
        """Private/dunder attributes raise AttributeError rather than leaking into _data."""
        state = State({"_secret": "hidden"})
        with pytest.raises(AttributeError):
            _ = state._secret


class TestStateConcurrency:
    """Tests for asyncio.Lock concurrency helpers on State."""

    @pytest.mark.asyncio
    async def test_state_lock_serializes_async_updates(self):
        """async with state.lock(): prevents interleaved read-modify-write races."""
        state = State({"count": 0})

        async def worker():
            async with state.lock():
                current = state.count
                await asyncio.sleep(0.005)
                state.count = current + 1

        await asyncio.gather(*(worker() for _ in range(10)))
        assert state.count == 10

    @pytest.mark.asyncio
    async def test_state_atomic_context_manager(self):
        """async with state.atomic() as s: yields state while holding the lock."""
        state = State({"count": 0})

        async def worker():
            async with state.atomic() as s:
                current = s.count
                await asyncio.sleep(0.005)
                s.count = current + 1

        await asyncio.gather(*(worker() for _ in range(10)))
        assert state.count == 10


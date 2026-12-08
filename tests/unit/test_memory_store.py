"""Tests for MemorySessionStore."""

import asyncio

import pytest

from refast.session.stores.memory import MemorySessionStore


class TestMemorySessionStore:
    """Tests for MemorySessionStore class."""

    @pytest.fixture
    def store(self):
        """Create a memory store fixture."""
        return MemorySessionStore(default_ttl=60)

    @pytest.mark.asyncio
    async def test_set_and_get(self, store):
        """Test setting and getting session data."""
        await store.set("session-1", {"key": "value"})
        data = await store.get("session-1")
        assert data is not None
        assert data["key"] == "value"

    @pytest.mark.asyncio
    async def test_get_nonexistent(self, store):
        """Test getting nonexistent session."""
        data = await store.get("nonexistent")
        assert data is None

    @pytest.mark.asyncio
    async def test_delete(self, store):
        """Test deleting session."""
        await store.set("session-1", {"key": "value"})
        await store.delete("session-1")
        data = await store.get("session-1")
        assert data is None

    @pytest.mark.asyncio
    async def test_delete_nonexistent(self, store):
        """Test deleting nonexistent session."""
        await store.delete("nonexistent")  # Should not raise

    @pytest.mark.asyncio
    async def test_exists(self, store):
        """Test checking session existence."""
        await store.set("session-1", {})
        assert await store.exists("session-1")
        assert not await store.exists("nonexistent")

    @pytest.mark.asyncio
    async def test_expired_session(self, store):
        """Test expired session is not returned."""
        await store.set("session-1", {"key": "value"}, ttl=0)
        await asyncio.sleep(0.01)
        data = await store.get("session-1")
        assert data is None

    @pytest.mark.asyncio
    async def test_unexpired_session(self, store):
        """Test unexpired session is returned."""
        await store.set("session-1", {"key": "value"}, ttl=3600)
        data = await store.get("session-1")
        assert data is not None

    @pytest.mark.asyncio
    async def test_clear_expired(self, store):
        """Test clearing expired sessions."""
        await store.set("session-1", {}, ttl=0)
        await store.set("session-2", {}, ttl=3600)

        await asyncio.sleep(0.01)

        count = await store.clear_expired()
        assert count == 1
        assert not await store.exists("session-1")
        assert await store.exists("session-2")

    @pytest.mark.asyncio
    async def test_clear_all(self, store):
        """Test clearing all sessions."""
        await store.set("session-1", {})
        await store.set("session-2", {})
        await store.clear_all()
        assert store.session_count() == 0

    @pytest.mark.asyncio
    async def test_session_count(self, store):
        """Test getting session count."""
        assert store.session_count() == 0
        await store.set("session-1", {})
        assert store.session_count() == 1
        await store.set("session-2", {})
        assert store.session_count() == 2

    @pytest.mark.asyncio
    async def test_touch(self, store):
        """Test touching session to extend TTL."""
        await store.set("session-1", {"key": "value"}, ttl=1)
        result = await store.touch("session-1", ttl=3600)
        assert result is True

    @pytest.mark.asyncio
    async def test_touch_nonexistent(self, store):
        """Test touching nonexistent session."""
        result = await store.touch("nonexistent")
        assert result is False

    @pytest.mark.asyncio
    async def test_default_ttl(self):
        """Test default TTL is used."""
        store = MemorySessionStore(default_ttl=1)
        await store.set("session-1", {})

        # Should still exist immediately
        assert await store.exists("session-1")

    @pytest.mark.asyncio
    async def test_overwrite_session(self, store):
        """Test overwriting existing session."""
        await store.set("session-1", {"v": 1})
        await store.set("session-1", {"v": 2})
        data = await store.get("session-1")
        assert data["v"] == 2

    @pytest.mark.asyncio
    async def test_concurrent_access(self, store):
        """Test concurrent access is safe."""

        async def set_session(i):
            await store.set(f"session-{i}", {"value": i})

        await asyncio.gather(*[set_session(i) for i in range(100)])
        assert store.session_count() == 100

    @pytest.mark.asyncio
    async def test_start_stop_cleanup(self, store):
        """Test starting and stopping cleanup task."""
        await store.start_cleanup()
        assert store._cleanup_task is not None

        await store.stop_cleanup()
        assert store._cleanup_task is None

    def test_max_entries_validation(self):
        """max_entries <= 0 must raise ValueError."""
        with pytest.raises(ValueError):
            MemorySessionStore(max_entries=0)
        with pytest.raises(ValueError):
            MemorySessionStore(max_entries=-5)

    @pytest.mark.asyncio
    async def test_lru_eviction_on_max_entries(self):
        """Store evicts least-recently-used entry when max_entries is reached."""
        store = MemorySessionStore(default_ttl=60, max_entries=2)
        await store.set("s1", {"v": 1})
        await store.set("s2", {"v": 2})

        # Touch s1 via get() so s2 becomes least-recently-used
        assert await store.get("s1") == {"v": 1}

        await store.set("s3", {"v": 3})
        assert store.session_count() == 2
        assert await store.get("s2") is None
        assert await store.get("s1") == {"v": 1}
        assert await store.get("s3") == {"v": 3}
        await store.stop_cleanup()

    @pytest.mark.asyncio
    async def test_expired_purged_before_lru_eviction(self):
        """Expired entries are purged before evicting live entries at max_entries."""
        store = MemorySessionStore(default_ttl=60, max_entries=2)
        await store.set("expired", {"v": 0}, ttl=0)
        await store.set("live", {"v": 1}, ttl=60)
        await store.set("new", {"v": 2}, ttl=60)

        assert store.session_count() == 2
        assert await store.get("expired") is None
        assert await store.get("live") == {"v": 1}
        assert await store.get("new") == {"v": 2}
        await store.stop_cleanup()

    @pytest.mark.asyncio
    async def test_deep_copy_isolation_on_get_and_set(self, store):
        """Nested mutations outside the store must never leak into stored data."""
        original = {"nested": {"items": [1, 2]}}
        await store.set("s1", original)
        original["nested"]["items"].append(999)

        fetched1 = await store.get("s1")
        assert fetched1 == {"nested": {"items": [1, 2]}}
        fetched1["nested"]["items"].append(888)

        fetched2 = await store.get("s1")
        assert fetched2 == {"nested": {"items": [1, 2]}}
        await store.stop_cleanup()

    @pytest.mark.asyncio
    async def test_auto_starts_cleanup_lazily(self):
        """Cleanup task starts lazily when running inside an event loop."""
        store = MemorySessionStore(default_ttl=60, cleanup_interval=300)
        assert store._cleanup_task is None
        await store.set("s1", {"a": 1})
        assert store._cleanup_task is not None
        assert not store._cleanup_task.done()
        await store.stop_cleanup()

    @pytest.mark.asyncio
    async def test_touch_expired_returns_false(self, store):
        """touch() on an expired session removes it and returns False."""
        await store.set("s1", {"a": 1}, ttl=0)
        assert await store.touch("s1", ttl=60) is False
        assert store.session_count() == 0
        await store.stop_cleanup()


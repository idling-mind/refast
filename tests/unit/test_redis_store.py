"""Unit tests for RedisSessionStore (timeouts, error handling, TTL guard, and CAS concurrency)."""

import asyncio
import json
import logging
from typing import Any

import pytest

from refast.session.session import Session, SessionData
from refast.session.stores import redis as redis_mod
from refast.session.stores.base import SessionConflictError
from refast.session.stores.redis import RedisError, RedisSessionStore


class FakeAsyncRedis:
    """In-memory async fake Redis client implementing GET, SETEX, DELETE, EXISTS, EXPIRE, EVAL."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}
        self.setex_calls: list[tuple[str, int, str]] = []
        self.closed = False
        self.aclosed = False
        self.raise_on_op: dict[str, Exception] = {}

    async def get(self, key: str) -> Any:
        if "get" in self.raise_on_op:
            raise self.raise_on_op["get"]
        return self.data.get(key)

    async def setex(self, key: str, ttl: int, value: str) -> None:
        if "setex" in self.raise_on_op:
            raise self.raise_on_op["setex"]
        if ttl <= 0:
            raise RedisError("ERR invalid expire time in 'setex' command")
        self.setex_calls.append((key, ttl, value))
        self.data[key] = value
        self.ttls[key] = ttl

    async def delete(self, key: str) -> int:
        if "delete" in self.raise_on_op:
            raise self.raise_on_op["delete"]
        existed = key in self.data
        self.data.pop(key, None)
        self.ttls.pop(key, None)
        return 1 if existed else 0

    async def exists(self, key: str) -> int:
        if "exists" in self.raise_on_op:
            raise self.raise_on_op["exists"]
        return 1 if key in self.data else 0

    async def expire(self, key: str, ttl: int) -> int:
        if "expire" in self.raise_on_op:
            raise self.raise_on_op["expire"]
        if key not in self.data:
            return 0
        self.ttls[key] = ttl
        return 1

    async def eval(
        self,
        script: str,
        numkeys: int,
        key: str,
        expected: int,
        payload_json: str,
        ttl: int,
    ) -> list[int]:
        if "eval" in self.raise_on_op:
            raise self.raise_on_op["eval"]
        assert numkeys == 1
        current_raw = self.data.get(key)
        current_ver = 0
        if current_raw is not None:
            try:
                decoded = json.loads(current_raw)
                if isinstance(decoded, dict) and isinstance(decoded.get("_version"), int):
                    current_ver = decoded["_version"]
            except Exception:
                pass
        if expected >= 0 and current_ver != expected:
            return [0, current_ver]
        next_ver = current_ver + 1
        obj = json.loads(payload_json)
        obj["_version"] = next_ver
        self.data[key] = json.dumps(obj)
        self.ttls[key] = ttl
        return [1, next_ver]

    async def aclose(self) -> None:
        self.aclosed = True

    async def close(self) -> None:
        self.closed = True


class LegacyCloseRedis(FakeAsyncRedis):
    """Fake Redis client that only exposes legacy close() without aclose()."""

    aclose = None  # type: ignore[assignment]


@pytest.fixture
def enable_redis(monkeypatch):
    """Enable REDIS_AVAILABLE for testing without requiring the redis package."""
    monkeypatch.setattr(redis_mod, "REDIS_AVAILABLE", True)


class TestRedisSessionStoreInit:
    """Tests for RedisSessionStore initialization and configuration."""

    def test_raises_import_error_when_redis_unavailable(self, monkeypatch):
        monkeypatch.setattr(redis_mod, "REDIS_AVAILABLE", False)
        with pytest.raises(ImportError, match="Redis is not installed"):
            RedisSessionStore(redis_url="redis://localhost:6379/0")

    def test_raises_value_error_without_url_or_client(self, enable_redis):
        with pytest.raises(ValueError, match="Either redis_url or client"):
            RedisSessionStore()

    def test_from_url_passes_timeouts_and_pool_settings(self, enable_redis, monkeypatch):
        captured: dict[str, Any] = {}
        fake_client = FakeAsyncRedis()

        class FakeRedisModule:
            @staticmethod
            def from_url(url: str, **kwargs: Any) -> FakeAsyncRedis:
                captured["url"] = url
                captured["kwargs"] = kwargs
                return fake_client

        monkeypatch.setattr(redis_mod, "redis", FakeRedisModule)
        store = RedisSessionStore(
            redis_url="redis://localhost:6379/1",
            socket_connect_timeout=3.5,
            socket_timeout=4.0,
            health_check_interval=15,
            max_connections=25,
        )
        assert captured["url"] == "redis://localhost:6379/1"
        assert captured["kwargs"] == {
            "socket_connect_timeout": 3.5,
            "socket_timeout": 4.0,
            "health_check_interval": 15,
            "max_connections": 25,
        }
        assert store._owned_client is True

    @pytest.mark.asyncio
    async def test_close_prefers_aclose_and_falls_back_to_close(self, enable_redis, monkeypatch):
        fake_modern = FakeAsyncRedis()
        fake_legacy = LegacyCloseRedis()

        class FakeRedisModule:
            clients = [fake_modern, fake_legacy]

            @classmethod
            def from_url(cls, url: str, **kwargs: Any) -> Any:
                return cls.clients.pop(0)

        monkeypatch.setattr(redis_mod, "redis", FakeRedisModule)

        store1 = RedisSessionStore(redis_url="redis://localhost:6379/0")
        await store1.close()
        assert fake_modern.aclosed is True
        assert fake_modern.closed is False

        store2 = RedisSessionStore(redis_url="redis://localhost:6379/0")
        await store2.close()
        assert fake_legacy.closed is True

        # Unowned client is NOT closed
        external = FakeAsyncRedis()
        store3 = RedisSessionStore(client=external)
        await store3.close()
        assert external.aclosed is False
        assert external.closed is False


class TestRedisSessionStoreOperations:
    """Tests for RedisSessionStore CRUD, TTL guards, and error handling."""

    @pytest.mark.asyncio
    async def test_set_get_delete_exists_touch(self, enable_redis):
        client = FakeAsyncRedis()
        store = RedisSessionStore(client=client, prefix="sess:", default_ttl=120)

        await store.set("s1", {"user": "alice"})
        assert await store.exists("s1") is True
        fetched = await store.get("s1")
        assert fetched is not None
        assert fetched["user"] == "alice"
        assert fetched["_version"] == 1
        assert client.ttls["sess:s1"] == 120

        assert await store.touch("s1", ttl=600) is True
        assert client.ttls["sess:s1"] == 600

        await store.delete("s1")
        assert await store.exists("s1") is False
        assert await store.get("s1") is None

    @pytest.mark.asyncio
    async def test_set_with_non_positive_ttl_deletes_without_setex_zero(self, enable_redis):
        """ttl <= 0 deletes the key immediately instead of crashing SETEX 0."""
        client = FakeAsyncRedis()
        store = RedisSessionStore(client=client)

        await store.set("s1", {"user": "alice"}, ttl=60)
        assert await store.exists("s1") is True

        await store.set("s1", {"user": "alice"}, ttl=0)
        assert await store.exists("s1") is False

        await store.set("s1", {"user": "alice"}, ttl=-10)
        assert await store.exists("s1") is False

        assert await store.touch("s1", ttl=0) is False

    @pytest.mark.asyncio
    async def test_get_handles_malformed_and_bytes_payloads(self, enable_redis, caplog):
        """get() handles bytes, corrupted JSON, non-dict JSON, and bad UTF-8 cleanly."""
        client = FakeAsyncRedis()
        store = RedisSessionStore(client=client, prefix="p:")

        # Valid UTF-8 bytes payload
        client.data["p:bytes_ok"] = b'{"hello": "world"}'
        assert await store.get("bytes_ok") == {"hello": "world"}

        with caplog.at_level(logging.WARNING):
            # Malformed JSON
            client.data["p:bad_json"] = "{not valid json"
            assert await store.get("bad_json") is None

            # Non-dict JSON
            client.data["p:non_dict"] = "[1, 2, 3]"
            assert await store.get("non_dict") is None

            # Invalid UTF-8 bytes
            client.data["p:bad_utf8"] = b"\xff\xfe\xfd"
            assert await store.get("bad_utf8") is None

    @pytest.mark.asyncio
    async def test_redis_errors_handled_cleanly(self, enable_redis, caplog):
        """RedisError is logged cleanly on get/exists/touch/delete and propagated on set."""
        client = FakeAsyncRedis()
        store = RedisSessionStore(client=client)

        with caplog.at_level(logging.ERROR):
            client.raise_on_op["get"] = RedisError("connection reset")
            assert await store.get("s1") is None

            client.raise_on_op["exists"] = RedisError("connection reset")
            assert await store.exists("s1") is False

            client.raise_on_op["expire"] = RedisError("connection reset")
            assert await store.touch("s1", ttl=60) is False

            client.raise_on_op["delete"] = RedisError("connection reset")
            await store.delete("s1")  # Should not raise

            client.raise_on_op["setex"] = RedisError("readonly replica")
            with pytest.raises(RedisError):
                await store.set("s1", {"k": "v"})


class TestRedisSessionStoreOptimisticConcurrency:
    """Tests for atomic Lua CAS and concurrent lost-update prevention."""

    @pytest.mark.asyncio
    async def test_cas_set_succeeds_and_rejects_stale_version(self, enable_redis):
        client = FakeAsyncRedis()
        store = RedisSessionStore(client=client)

        data1 = {"k": "v1"}
        await store.set("s1", data1, ttl=60, expected_version=0)
        assert data1["_version"] == 1

        data2 = {"k": "v2"}
        await store.set("s1", data2, ttl=60, expected_version=1)
        assert data2["_version"] == 2

        # Stale version 1 must fail with SessionConflictError
        with pytest.raises(SessionConflictError):
            await store.set("s1", {"k": "stale"}, ttl=60, expected_version=1)

        stored = await store.get("s1")
        assert stored is not None
        assert stored["k"] == "v2"
        assert stored["_version"] == 2

    @pytest.mark.asyncio
    async def test_update_retries_on_conflict_preventing_lost_updates(self, enable_redis):
        """Concurrent update() calls retry CAS so increments are never lost."""
        client = FakeAsyncRedis()
        store = RedisSessionStore(client=client)

        async def increment(i: int) -> None:
            def updater(current: dict[str, Any] | None) -> dict[str, Any]:
                base = current or {"count": 0, "items": []}
                base["count"] = base.get("count", 0) + 1
                base["items"] = base.get("items", []) + [i]
                return base

            await store.update("counter", updater, ttl=60, max_retries=20)

        await asyncio.gather(*(increment(i) for i in range(10)))
        final = await store.get("counter")
        assert final is not None
        assert final["count"] == 10
        assert sorted(final["items"]) == list(range(10))

    @pytest.mark.asyncio
    async def test_session_save_merges_concurrent_disjoint_mutations(self, enable_redis):
        """Two Session instances loaded at same version merge disjoint keys without lost update."""
        client = FakeAsyncRedis()
        store = RedisSessionStore(client=client)

        initial = Session(store=store)
        initial.set("base", True)
        await initial.save(ttl=300)
        sid = initial.id

        # Simulate two concurrent workers loading the same session version
        raw_a = await store.get(sid)
        raw_b = await store.get(sid)
        assert raw_a is not None and raw_b is not None

        sess_a = Session(SessionData.from_dict(raw_a), store=store, is_new=False)
        sess_b = Session(SessionData.from_dict(raw_b), store=store, is_new=False)

        sess_a.set("cart", ["book"])
        sess_b.set("theme", "dark")

        await sess_a.save(ttl=300)
        await sess_b.save(ttl=300)

        merged_raw = await store.get(sid)
        assert merged_raw is not None
        merged = SessionData.from_dict(merged_raw)
        assert merged.data == {"base": True, "cart": ["book"], "theme": "dark"}

"""Unit tests for browser storage management."""

import asyncio
import json
import logging

import pytest

from refast.store import JSONEncoder, LocalStore, SessionStore, Store


class MockApp:
    """Mock RefastApp holding a secret key."""

    def __init__(self, secret_key: str | None = None):
        self.secret_key = secret_key


class MockContext:
    """Mock context for testing."""

    def __init__(self, secret_key: str | None = None):
        self._websocket = None
        self._app = MockApp(secret_key=secret_key)


class TestJSONEncoder:
    """Tests for JSONEncoder class."""

    def test_encode_string(self):
        """Test encoding a string value."""
        encoder = JSONEncoder()
        result = encoder.encode("hello")
        assert result == '"hello"'

    def test_encode_number(self):
        """Test encoding a number value."""
        encoder = JSONEncoder()
        result = encoder.encode(42)
        assert result == "42"

    def test_encode_dict(self):
        """Test encoding a dictionary."""
        encoder = JSONEncoder()
        result = encoder.encode({"key": "value", "num": 123})
        parsed = json.loads(result)
        assert parsed == {"key": "value", "num": 123}

    def test_encode_list(self):
        """Test encoding a list."""
        encoder = JSONEncoder()
        result = encoder.encode([1, 2, 3, "four"])
        assert json.loads(result) == [1, 2, 3, "four"]

    def test_encode_nested(self):
        """Test encoding nested structures."""
        encoder = JSONEncoder()
        data = {"users": [{"name": "Alice"}, {"name": "Bob"}], "count": 2}
        result = encoder.encode(data)
        assert json.loads(result) == data

    def test_decode_string(self):
        """Test decoding a string value."""
        encoder = JSONEncoder()
        result = encoder.decode('"hello"')
        assert result == "hello"

    def test_decode_number(self):
        """Test decoding a number value."""
        encoder = JSONEncoder()
        result = encoder.decode("42")
        assert result == 42

    def test_decode_dict(self):
        """Test decoding a dictionary."""
        encoder = JSONEncoder()
        result = encoder.decode('{"key": "value"}')
        assert result == {"key": "value"}

    def test_decode_list(self):
        """Test decoding a list."""
        encoder = JSONEncoder()
        result = encoder.decode("[1, 2, 3]")
        assert result == [1, 2, 3]


class TestLocalStore:
    """Tests for LocalStore class."""

    def test_storage_type(self):
        """Test that storage type is 'local'."""
        ctx = MockContext()
        store = LocalStore(ctx)
        assert store.storage_type == "local"

    def test_get_storage_key_prefix(self):
        """Test the storage key prefix."""
        ctx = MockContext()
        store = LocalStore(ctx)
        assert store._get_storage_key_prefix() == "refast:local:"

    def test_set_and_get(self):
        """Test setting and getting a value."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set("key", "value")
        assert store.get("key") == "value"

    def test_get_default(self):
        """Test getting a non-existent key with default."""
        ctx = MockContext()
        store = LocalStore(ctx)
        assert store.get("missing", "default") == "default"

    def test_get_default_none(self):
        """Test getting a non-existent key without default."""
        ctx = MockContext()
        store = LocalStore(ctx)
        assert store.get("missing") is None

    def test_set_many(self):
        """Test setting multiple values at once."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set_many({"a": 1, "b": 2, "c": 3})
        assert store.get("a") == 1
        assert store.get("b") == 2
        assert store.get("c") == 3

    def test_delete(self):
        """Test deleting a key."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set("key", "value")
        store.delete("key")
        assert store.get("key") is None

    def test_delete_nonexistent(self):
        """Test deleting a non-existent key doesn't raise."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.delete("missing")  # Should not raise

    def test_clear(self):
        """Test clearing all values."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set_many({"a": 1, "b": 2})
        store.clear()
        assert store.get("a") is None
        assert store.get("b") is None

    def test_contains(self):
        """Test __contains__ method."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set("exists", True)
        assert "exists" in store
        assert "missing" not in store

    def test_getitem(self):
        """Test bracket notation for getting."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set("key", "value")
        assert store["key"] == "value"

    def test_setitem(self):
        """Test bracket notation for setting."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store["key"] = "value"
        assert store.get("key") == "value"

    def test_delitem(self):
        """Test bracket notation for deleting."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store["key"] = "value"
        del store["key"]
        assert "key" not in store

    def test_keys(self):
        """Test getting all keys."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set_many({"a": 1, "b": 2, "c": 3})
        assert sorted(store.keys()) == ["a", "b", "c"]

    def test_values(self):
        """Test getting all values."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set_many({"a": 1, "b": 2, "c": 3})
        assert sorted(store.values()) == [1, 2, 3]

    def test_items(self):
        """Test getting all items."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set_many({"a": 1, "b": 2})
        items = dict(store.items())
        assert items == {"a": 1, "b": 2}

    def test_get_all(self):
        """Test getting all data."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set_many({"a": 1, "b": 2})
        assert store.get_all() == {"a": 1, "b": 2}

    def test_get_all_returns_copy(self):
        """Test that get_all returns a copy."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set("key", "value")
        data = store.get_all()
        data["key"] = "modified"
        assert store.get("key") == "value"


class TestSessionStore:
    """Tests for SessionStore class."""

    def test_storage_type(self):
        """Test that storage type is 'session'."""
        ctx = MockContext()
        store = SessionStore(ctx)
        assert store.storage_type == "session"

    def test_get_storage_key_prefix(self):
        """Test the storage key prefix."""
        ctx = MockContext()
        store = SessionStore(ctx)
        assert store._get_storage_key_prefix() == "refast:session:"

    def test_basic_operations(self):
        """Test basic set/get operations."""
        ctx = MockContext()
        store = SessionStore(ctx)
        store.set("wizard_step", 3)
        assert store.get("wizard_step") == 3


class TestStore:
    """Tests for Store container class."""

    def test_local_property(self):
        """Test access to local storage."""
        ctx = MockContext()
        store = Store(ctx)
        assert isinstance(store.local, LocalStore)
        assert store.local.storage_type == "local"

    def test_session_property(self):
        """Test access to session storage."""
        ctx = MockContext()
        store = Store(ctx)
        assert isinstance(store.session, SessionStore)
        assert store.session.storage_type == "session"

    def test_local_and_session_independent(self):
        """Test that local and session storage are independent."""
        ctx = MockContext()
        store = Store(ctx)
        store.local.set("key", "local_value")
        store.session.set("key", "session_value")
        assert store.local.get("key") == "local_value"
        assert store.session.get("key") == "session_value"

    def test_load_from_browser(self):
        """Test loading data from browser storage."""
        ctx = MockContext()
        store = Store(ctx)
        store._load_from_browser(
            {
                "local": {
                    "theme": "dark",  # Plain string
                    "count": "42",  # JSON number as string
                },
                "session": {
                    "step": "3",
                },
            }
        )
        assert store.local.get("theme") == "dark"
        assert store.local.get("count") == 42
        assert store.session.get("step") == 3

    def test_load_from_browser_partial(self):
        """Test loading with only one storage type."""
        ctx = MockContext()
        store = Store(ctx)
        store._load_from_browser({"local": {"key": "value"}})
        assert store.local.get("key") == "value"
        assert store.session.get("key") is None

    async def test_sync_calls_context_method(self):
        """Test that sync() calls the context's _sync_store_from_browser method."""
        sync_called = False

        class MockContextWithSync:
            _websocket = None

            async def _sync_store_from_browser(self):
                nonlocal sync_called
                sync_called = True

        ctx = MockContextWithSync()
        store = Store(ctx)
        await store.sync()
        assert sync_called


class TestPendingUpdates:
    """Tests for pending update queue."""

    def test_set_queues_update(self):
        """Test that set() queues an update."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set("key", "value")
        updates = store._get_pending_updates()
        assert len(updates) == 1
        assert updates[0]["storageType"] == "local"
        assert updates[0]["operation"] == "set"
        assert updates[0]["key"] == "key"
        assert updates[0]["value"] == "value"  # Raw value, not JSON-encoded

    def test_delete_queues_update(self):
        """Test that delete() queues an update."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.delete("key")
        updates = store._get_pending_updates()
        assert len(updates) == 1
        assert updates[0]["operation"] == "delete"
        assert updates[0]["key"] == "key"

    def test_clear_queues_update(self):
        """Test that clear() queues an update."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.clear()
        updates = store._get_pending_updates()
        assert len(updates) == 1
        assert updates[0]["operation"] == "clear"
        assert updates[0]["key"] is None

    def test_set_many_queues_multiple_updates(self):
        """Test that set_many() queues multiple updates."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set_many({"a": 1, "b": 2})
        updates = store._get_pending_updates()
        assert len(updates) == 2

    def test_get_pending_updates_clears_queue(self):
        """Test that getting updates clears the queue."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set("key", "value")
        store._get_pending_updates()
        updates = store._get_pending_updates()
        assert len(updates) == 0

    def test_store_get_all_pending_updates(self):
        """Test getting updates from both stores."""
        ctx = MockContext()
        store = Store(ctx)
        store.local.set("local_key", "value")
        store.session.set("session_key", "value")
        updates = store._get_all_pending_updates()
        assert len(updates) == 2
        storage_types = {u["storageType"] for u in updates}
        assert storage_types == {"local", "session"}


class TestLoadFromBrowser:
    """Tests for loading data from browser storage."""

    def test_load_replaces_existing_flushed_data(self):
        """Test that loading replaces previously flushed data."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set("old", "data")
        store._get_pending_updates()  # Flush pending writes
        store._load_from_browser({"new": "data"})
        assert store.get("old") is None
        assert store.get("new") == "data"

    def test_load_preserves_unflushed_pending_writes(self):
        """Dirty/unflushed server writes survive resync _load_from_browser."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set("in_flight", "server_value")
        store.delete("removed_by_server")

        # Browser snapshot arrives before pending updates flush
        store._load_from_browser(
            {
                "browser_key": "from_js",
                "removed_by_server": "stale_browser_val",
                "in_flight": "stale_val",
            }
        )
        assert store.get("browser_key") == "from_js"
        assert store.get("in_flight") == "server_value"
        assert store.get("removed_by_server") is None

    def test_load_handles_invalid_json(self):
        """Test that invalid JSON is stored as plain string."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store._load_from_browser({"key": "not valid json"})
        assert store.get("key") == "not valid json"

    def test_load_handles_nested_data(self):
        """Test loading complex nested data."""
        ctx = MockContext()
        store = LocalStore(ctx)
        data = {"user": {"name": "Alice", "prefs": {"theme": "dark"}}}
        # Browser sends JSON-stringified objects
        store._load_from_browser({"user": json.dumps(data["user"])})
        assert store.get("user") == data["user"]

    @pytest.mark.parametrize("bad_payload", [None, ["not", "a", "dict"], 123, "raw-string"])
    def test_load_ignores_non_dict_payloads(self, bad_payload, caplog):
        """Non-dict payloads must not crash or wipe existing cached data."""
        ctx = MockContext()
        store = Store(ctx)
        store.local.set("keep", "yes")
        store.local._get_pending_updates()

        with caplog.at_level(logging.WARNING):
            store._load_from_browser(bad_payload)  # type: ignore[arg-type]
            store._load_from_browser({"local": bad_payload, "session": bad_payload})  # type: ignore[dict-item]

        assert store.local.get("keep") == "yes"

    def test_preserves_exact_string_vs_json_types_roundtrip(self):
        """Strings like '42', 'true', 'null', '[1]' must NOT corrupt to int/bool/None/list."""
        ctx = MockContext()
        store = LocalStore(ctx)
        samples = {
            "str_int": "42",
            "str_zero_padded": "007",
            "str_bool": "true",
            "str_null": "null",
            "str_list": "[1, 2]",
            "str_dict": '{"a": 1}',
            "str_quoted": '"hello"',
            "str_prefixed": "__refast_str__:nested",
            "plain_str": "hello",
            "real_int": 42,
            "real_bool": True,
            "real_none": None,
            "real_list": [1, 2],
            "real_dict": {"a": 1},
        }
        store.set_many(samples)
        updates = store._get_pending_updates()

        # Simulate PersistentStateManager.ts writing to localStorage and reading back
        simulated_browser: dict[str, str] = {}
        for u in updates:
            val = u["value"]
            simulated_browser[u["key"]] = val if isinstance(val, str) else json.dumps(val)

        store2 = LocalStore(ctx)
        store2._load_from_browser(simulated_browser)

        for key, expected in samples.items():
            actual = store2.get(key)
            assert actual == expected
            assert type(actual) is type(expected)


class TestEncryptionFlag:
    """Tests for authenticated server-side encryption on BrowserStore."""

    def test_encrypt_without_secret_key_raises_value_error(self):
        """Enabling encrypt=True without a secret_key must fail loudly instead of plaintext."""
        ctx = MockContext(secret_key=None)
        with pytest.raises(ValueError, match="secret_key"):
            LocalStore(ctx, encrypt=True)

        with pytest.raises(ValueError, match="secret_key"):
            SessionStore(ctx, encrypt=True)

        with pytest.raises(ValueError, match="secret_key"):
            Store(ctx, encrypt=True)

    def test_encryption_roundtrip_and_no_plaintext_leak(self):
        """Encrypted values are authenticated ciphertext on the wire and round-trip cleanly."""
        ctx = MockContext(secret_key="super-secret-app-key")
        store = LocalStore(ctx, encrypt=True)
        store.set("token", "secret-jwt-123")
        store.set("pin", "42")
        store.set("count", 42)
        store.set("prefs", {"role": "admin", "flags": [True, False]})

        updates = store._get_pending_updates()
        assert len(updates) == 4
        browser_snapshot: dict[str, str] = {}
        for u in updates:
            assert u["encrypt"] is True
            wire = u["value"]
            assert isinstance(wire, str)
            assert wire.startswith("refast:enc:v1:")
            assert "secret-jwt-123" not in wire
            assert "admin" not in wire
            browser_snapshot[u["key"]] = wire

        # Random nonces mean encrypting the same value twice yields distinct ciphertexts
        store.set("token", "secret-jwt-123")
        wire2 = store._get_pending_updates()[0]["value"]
        assert wire2 != browser_snapshot["token"]

        # Decrypt round-trip via a fresh store with the same secret_key
        store2 = LocalStore(ctx, encrypt=True)
        store2._load_from_browser(browser_snapshot)
        assert store2.get("token") == "secret-jwt-123"
        assert store2.get("pin") == "42"
        assert isinstance(store2.get("pin"), str)
        assert store2.get("count") == 42
        assert isinstance(store2.get("count"), int)
        assert store2.get("prefs") == {"role": "admin", "flags": [True, False]}

    def test_tampered_swapped_and_plaintext_values_rejected(self, caplog):
        """Tampered, key-swapped (AAD), wrong-key, and plaintext values are rejected."""
        ctx = MockContext(secret_key="super-secret-app-key")
        store = LocalStore(ctx, encrypt=True)
        store.set("role", "user")
        wire_role = store._get_pending_updates()[0]["value"]

        # Tamper last character
        tampered = wire_role[:-1] + ("A" if wire_role[-1] != "A" else "B")

        with caplog.at_level(logging.WARNING):
            reader = LocalStore(ctx, encrypt=True)
            reader._load_from_browser(
                {
                    "role": tampered,  # tampered tag/ciphertext
                    "admin_flag": wire_role,  # AAD mismatch (swapped from 'role' key)
                    "injected": "plaintext-attack",  # unencrypted plaintext injection
                }
            )
            assert reader.get("role") is None
            assert reader.get("admin_flag") is None
            assert reader.get("injected") is None

            # Cross-storage swap (local -> session) also rejected by AAD
            session_reader = SessionStore(ctx, encrypt=True)
            session_reader._load_from_browser({"role": wire_role})
            assert session_reader.get("role") is None

            # Wrong secret key rejected
            wrong_ctx = MockContext(secret_key="different-key")
            wrong_reader = LocalStore(wrong_ctx, encrypt=True)
            wrong_reader._load_from_browser({"role": wire_role})
            assert wrong_reader.get("role") is None

    def test_no_encryption_by_default(self):
        """Test that encryption is disabled by default."""
        ctx = MockContext()
        store = LocalStore(ctx)
        store.set("key", "value")
        updates = store._get_pending_updates()
        assert updates[0]["encrypt"] is False


class TestBackgroundSyncCallback:
    """Tests for background sync task exception logging."""

    @pytest.mark.asyncio
    async def test_background_sync_exception_logged_via_done_callback(self, caplog):
        """Exceptions in background sync_store() tasks must be logged, not silently swallowed."""

        class FailingSyncContext(MockContext):
            async def sync_store(self):
                raise RuntimeError("ws send boom")

        ctx = FailingSyncContext()
        store = LocalStore(ctx)

        with caplog.at_level(logging.ERROR):
            store.set("k", "v")
            await asyncio.sleep(0.05)

        assert any("Background browser store sync failed" in r.message for r in caplog.records)
        assert len(store._background_tasks) == 0


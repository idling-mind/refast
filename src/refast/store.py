"""
Browser storage management for persistent state.

Provides access to browser's localStorage and sessionStorage from Python,
enabling state that persists across page refreshes and browser restarts.
"""

import asyncio
import base64
import copy
import hashlib
import hmac
import json
import logging
import secrets
import struct
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from refast.context import Context

logger = logging.getLogger(__name__)

_STR_TAG = "__refast_str__:"
_ENC_PREFIX = "refast:enc:v1:"
_ENC_VERSION = b"\x01"
_NONCE_SIZE = 16
_TAG_SIZE = 32


class _StoreCipher:
    """
    Authenticated symmetric cipher (HMAC-SHA256 CTR + Encrypt-then-MAC).

    Uses only Python standard library cryptographic primitives with domain-separated
    encryption and authentication subkeys derived from the application secret_key,
    and binds associated data (storage type + key name) to prevent cross-key swapping.
    """

    def __init__(self, secret_key: str):
        master = secret_key.encode("utf-8")
        self._enc_key = hmac.new(master, b"refast-store-enc-v1", hashlib.sha256).digest()
        self._mac_key = hmac.new(master, b"refast-store-mac-v1", hashlib.sha256).digest()

    def _keystream(self, nonce: bytes, length: int) -> bytes:
        blocks: list[bytes] = []
        generated = 0
        counter = 0
        while generated < length:
            block = hmac.new(
                self._enc_key,
                nonce + struct.pack(">Q", counter),
                hashlib.sha256,
            ).digest()
            blocks.append(block)
            generated += len(block)
            counter += 1
        return b"".join(blocks)[:length]

    def _compute_tag(self, version: bytes, nonce: bytes, aad: bytes, ciphertext: bytes) -> bytes:
        mac_input = version + nonce + struct.pack(">I", len(aad)) + aad + ciphertext
        return hmac.new(self._mac_key, mac_input, hashlib.sha256).digest()

    def encrypt(self, plaintext: str, *, aad: str = "") -> str:
        """Encrypt and authenticate a UTF-8 plaintext string."""
        nonce = secrets.token_bytes(_NONCE_SIZE)
        pt_bytes = plaintext.encode("utf-8")
        ks = self._keystream(nonce, len(pt_bytes))
        ct_bytes = bytes(a ^ b for a, b in zip(pt_bytes, ks, strict=True))
        tag = self._compute_tag(_ENC_VERSION, nonce, aad.encode("utf-8"), ct_bytes)
        token = base64.urlsafe_b64encode(_ENC_VERSION + nonce + ct_bytes + tag).decode("ascii")
        return f"{_ENC_PREFIX}{token}"

    def decrypt(self, token: str, *, aad: str = "") -> str:
        """Verify authentication tag and decrypt a token back to UTF-8 plaintext."""
        if not isinstance(token, str) or not token.startswith(_ENC_PREFIX):
            raise ValueError("Invalid encrypted store payload prefix")

        encoded = token[len(_ENC_PREFIX) :]
        try:
            raw = base64.urlsafe_b64decode(encoded.encode("ascii"))
        except Exception as exc:
            raise ValueError(f"Invalid base64 in encrypted payload: {exc}") from exc

        min_len = len(_ENC_VERSION) + _NONCE_SIZE + _TAG_SIZE
        if len(raw) < min_len:
            raise ValueError("Encrypted payload too short")

        version = raw[:1]
        if version != _ENC_VERSION:
            raise ValueError(f"Unsupported encryption version: {version!r}")

        nonce = raw[1 : 1 + _NONCE_SIZE]
        ct_bytes = raw[1 + _NONCE_SIZE : -_TAG_SIZE]
        tag = raw[-_TAG_SIZE:]

        expected_tag = self._compute_tag(version, nonce, aad.encode("utf-8"), ct_bytes)
        if not hmac.compare_digest(tag, expected_tag):
            raise ValueError("Encrypted payload authentication failed")

        ks = self._keystream(nonce, len(ct_bytes))
        pt_bytes = bytes(a ^ b for a, b in zip(ct_bytes, ks, strict=True))
        try:
            return pt_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"Decrypted payload is not valid UTF-8: {exc}") from exc


def _is_ambiguous_json_string(value: str) -> bool:
    """Return True if a string would be misinterpreted by json.loads or tag prefixes."""
    if value.startswith(_STR_TAG) or value.startswith(_ENC_PREFIX):
        return True
    try:
        json.loads(value)
        return True
    except (json.JSONDecodeError, ValueError):
        return False


class Encoder(Protocol):
    """Protocol for value encoding/decoding."""

    def encode(self, value: Any) -> str:
        """Encode a value to string for storage."""
        ...

    def decode(self, data: str) -> Any:
        """Decode a string back to value."""
        ...


class JSONEncoder:
    """Default JSON encoder for storage values."""

    def encode(self, value: Any) -> str:
        """Encode value to JSON string."""
        return json.dumps(value)

    def decode(self, data: str) -> Any:
        """Decode JSON string to value."""
        return json.loads(data)


class BrowserStore(ABC):
    """
    Abstract base class for browser storage.

    Provides a dict-like interface to browser storage (localStorage/sessionStorage).
    Values are synced to the browser via WebSocket and persisted client-side.

    Example:
        ```python
        # Get a value with default
        theme = ctx.store.local.get("theme", "light")

        # Set a value
        ctx.store.local.set("theme", "dark")

        # Check if key exists
        if "user_prefs" in ctx.store.local:
            prefs = ctx.store.local.get("user_prefs")
        ```
    """

    def __init__(
        self,
        storage_type: str,
        ctx: "Context",
        encoder: Encoder | None = None,
        encrypt: bool = False,
        secret_key: str | None = None,
    ):
        """
        Initialize the browser store.

        Args:
            storage_type: Either "local" or "session"
            ctx: The request context for WebSocket communication
            encoder: Custom encoder for serialization (default: JSONEncoder)
            encrypt: Whether to encrypt stored values server-side (default: False)
            secret_key: Optional encryption secret (falls back to ``ctx._app.secret_key``)

        Raises:
            ValueError: If ``encrypt=True`` and no secret_key is configured
        """
        self._storage_type = storage_type
        self._ctx = ctx
        self._encoder = encoder or JSONEncoder()
        self._encrypt = encrypt
        self._cipher: _StoreCipher | None = None
        if encrypt:
            resolved_secret = secret_key or getattr(getattr(ctx, "_app", None), "secret_key", None)
            if not resolved_secret or not isinstance(resolved_secret, str):
                raise ValueError(
                    "BrowserStore encryption requires a secret_key "
                    "(configure RefastApp(secret_key=...) or pass secret_key=...)"
                )
            self._cipher = _StoreCipher(resolved_secret)

        self._data: dict[str, Any] = {}
        self._pending_updates: list[dict[str, Any]] = []
        self._pending_ops: list[tuple[str, str | None, Any]] = []
        self._sync_scheduled = False
        self._background_tasks: set[asyncio.Task[Any]] = set()

    @property
    def storage_type(self) -> str:
        """Return the storage type (local or session)."""
        return self._storage_type

    def get(self, key: str, default: Any = None) -> Any:
        """
        Get a value from storage.

        Args:
            key: The key to retrieve
            default: Default value if key doesn't exist

        Returns:
            The stored value or default

        Note:
            This returns the cached value. If JavaScript has modified
            localStorage directly, call `await ctx.store.sync()` first
            to refresh the cache from the browser.
        """
        return self._data.get(key, default)

    def get_all(self) -> dict[str, Any]:
        """
        Get all stored values.

        Returns:
            Deep-copied dictionary of all stored key-value pairs
        """
        return copy.deepcopy(self._data)

    def set(self, key: str, value: Any) -> None:
        """
        Set a value in storage.

        The value is immediately available locally and will be
        synced to the browser on the next WebSocket message.

        Args:
            key: The key to set
            value: The value to store (must be JSON-serializable)
        """
        self._data[key] = value
        self._queue_update("set", key, value)

    def set_many(self, data: dict[str, Any]) -> None:
        """
        Set multiple values at once.

        Args:
            data: Dictionary of key-value pairs to set
        """
        self._data.update(data)
        for key, value in data.items():
            self._queue_update("set", key, value)

    def delete(self, key: str) -> None:
        """
        Delete a key from storage.

        Args:
            key: The key to delete
        """
        if key in self._data:
            del self._data[key]
        self._queue_update("delete", key)

    def clear(self) -> None:
        """Clear all values from storage."""
        self._data.clear()
        self._queue_update("clear", None)

    def __contains__(self, key: str) -> bool:
        """Check if key exists in storage."""
        return key in self._data

    def __getitem__(self, key: str) -> Any:
        """Get a value using bracket notation."""
        return self._data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        """Set a value using bracket notation."""
        self.set(key, value)

    def __delitem__(self, key: str) -> None:
        """Delete a value using bracket notation."""
        self.delete(key)

    def keys(self) -> list[str]:
        """Return all keys in storage."""
        return list(self._data.keys())

    def values(self) -> list[Any]:
        """Return all values in storage."""
        return list(self._data.values())

    def items(self) -> list[tuple[str, Any]]:
        """Return all key-value pairs in storage."""
        return list(self._data.items())

    def _encode_wire_value(self, key: str, value: Any) -> Any:
        """Encode a Python value for transmission to browser storage."""
        if self._cipher is not None:
            encoded_json = self._encoder.encode(value)
            return self._cipher.encrypt(encoded_json, aad=f"{self._storage_type}:{key}")
        if isinstance(value, str):
            if _is_ambiguous_json_string(value):
                return f"{_STR_TAG}{value}"
            return value
        return value

    def _decode_browser_value(self, key: str, raw_value: Any) -> tuple[bool, Any]:
        """Decode a value received from browser storage. Returns ``(ok, value)``."""
        if self._cipher is not None:
            if not isinstance(raw_value, str):
                logger.warning(
                    "Ignoring non-string encrypted store value for %s:%s",
                    self._storage_type,
                    key,
                )
                return False, None
            try:
                plaintext = self._cipher.decrypt(raw_value, aad=f"{self._storage_type}:{key}")
                return True, self._encoder.decode(plaintext)
            except (ValueError, json.JSONDecodeError, TypeError) as exc:
                logger.warning(
                    "Failed to decrypt browser store key %s:%s (%s); ignoring value",
                    self._storage_type,
                    key,
                    exc,
                )
                return False, None

        if isinstance(raw_value, str):
            if raw_value.startswith(_STR_TAG):
                return True, raw_value[len(_STR_TAG) :]
            try:
                return True, json.loads(raw_value)
            except (json.JSONDecodeError, TypeError):
                return True, raw_value

        return True, raw_value

    def _queue_update(self, operation: str, key: str | None, value: Any = None) -> None:
        """Queue an update and schedule automatic sync to browser."""
        update: dict[str, Any] = {
            "storageType": self._storage_type,
            "operation": operation,
            "key": key,
            "encrypt": self._encrypt,
        }
        if operation == "set" and key is not None:
            update["value"] = self._encode_wire_value(key, value)
        self._pending_updates.append(update)
        self._pending_ops.append((operation, key, copy.deepcopy(value)))

        # Auto-schedule sync if not already scheduled
        self._schedule_sync()

    def _schedule_sync(self) -> None:
        """Schedule an automatic sync to the browser."""
        if self._sync_scheduled:
            return

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # No running event loop - sync will happen manually or after callback
            return

        self._sync_scheduled = True
        loop.call_soon(self._do_sync)

    def _do_sync(self) -> None:
        """Perform the actual sync by creating a tracked background task."""
        self._sync_scheduled = False
        try:
            loop = asyncio.get_running_loop()
            task = loop.create_task(self._ctx.sync_store())
            self._background_tasks.add(task)
            task.add_done_callback(self._on_sync_task_done)
        except RuntimeError:
            # No running event loop
            pass

    def _on_sync_task_done(self, task: asyncio.Task[Any]) -> None:
        """Log any unhandled exception from background browser store sync tasks."""
        self._background_tasks.discard(task)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.error("Background browser store sync failed: %s", exc, exc_info=exc)

    def _load_from_browser(self, data: dict[str, str]) -> None:
        """
        Load data received from browser storage.

        Validates that ``data`` is a dictionary and replays any unflushed
        server-side pending updates on top of the browser snapshot so in-flight
        mutations are never lost during ``resync_store``.

        Args:
            data: Dictionary of key-value pairs from browser
        """
        if not isinstance(data, dict):
            logger.warning(
                "Ignoring non-dict browser store payload for %s (got %s)",
                self._storage_type,
                type(data).__name__,
            )
            return

        loaded: dict[str, Any] = {}
        for key, raw_value in data.items():
            if not isinstance(key, str):
                continue
            ok, decoded = self._decode_browser_value(key, raw_value)
            if ok:
                loaded[key] = decoded

        # Preserve any dirty/unflushed server writes
        for operation, key, val in self._pending_ops:
            if operation == "set" and key is not None:
                loaded[key] = copy.deepcopy(val)
            elif operation == "delete" and key is not None:
                loaded.pop(key, None)
            elif operation == "clear":
                loaded.clear()

        self._data = loaded

    def _get_pending_updates(self) -> list[dict[str, Any]]:
        """Get and clear pending updates."""
        updates = self._pending_updates.copy()
        self._pending_updates.clear()
        self._pending_ops.clear()
        return updates

    @abstractmethod
    def _get_storage_key_prefix(self) -> str:
        """Get the prefix for storage keys."""
        ...


class LocalStore(BrowserStore):
    """
    Access to browser's localStorage.

    Data persists across page refreshes and browser restarts.
    Shared across all tabs/windows of the same origin.

    Example:
        ```python
        @ui.page("/settings")
        def settings(ctx: Context):
            # Load user's theme preference
            theme = ctx.store.local.get("theme", "light")
            return SettingsPage(theme=theme)

        async def save_theme(ctx: Context, theme: str):
            # Save theme - persists even after browser restart
            ctx.store.local.set("theme", theme)
            await ctx.refresh()
        ```
    """

    def __init__(
        self,
        ctx: "Context",
        encoder: Encoder | None = None,
        encrypt: bool = False,
        secret_key: str | None = None,
    ):
        super().__init__("local", ctx, encoder, encrypt, secret_key=secret_key)

    def _get_storage_key_prefix(self) -> str:
        return "refast:local:"


class SessionStore(BrowserStore):
    """
    Access to browser's sessionStorage.

    Data persists across page refreshes but NOT across browser restarts.
    Each tab/window has its own sessionStorage.

    Example:
        ```python
        @ui.page("/wizard")
        def wizard(ctx: Context):
            # Load current wizard step (persists across refresh)
            step = ctx.store.session.get("wizard_step", 1)
            return WizardPage(step=step)

        async def next_step(ctx: Context):
            # Save step - persists until tab is closed
            step = ctx.store.session.get("wizard_step", 1)
            ctx.store.session.set("wizard_step", step + 1)
            await ctx.refresh()
        ```
    """

    def __init__(
        self,
        ctx: "Context",
        encoder: Encoder | None = None,
        encrypt: bool = False,
        secret_key: str | None = None,
    ):
        super().__init__("session", ctx, encoder, encrypt, secret_key=secret_key)

    def _get_storage_key_prefix(self) -> str:
        return "refast:session:"


class Store:
    """
    Container for browser storage access.

    Provides access to both localStorage and sessionStorage via
    `ctx.store.local` and `ctx.store.session`.

    Example:
        ```python
        # localStorage - persists across browser restarts
        ctx.store.local.set("user_id", 123)

        # sessionStorage - persists until tab is closed
        ctx.store.session.set("temp_data", {"key": "value"})

        # Sync from browser to get JS-modified values
        await ctx.store.sync()
        value = ctx.store.local.get("js_set_key")
        ```
    """

    def __init__(
        self,
        ctx: "Context",
        encoder: Encoder | None = None,
        encrypt: bool = False,
        secret_key: str | None = None,
    ):
        """
        Initialize the store container.

        Args:
            ctx: The request context
            encoder: Custom encoder for serialization
            encrypt: Whether to encrypt stored values
            secret_key: Optional encryption secret (falls back to ``ctx._app.secret_key``)
        """
        self._ctx = ctx
        self._local = LocalStore(ctx, encoder, encrypt, secret_key=secret_key)
        self._session = SessionStore(ctx, encoder, encrypt, secret_key=secret_key)

    @property
    def local(self) -> LocalStore:
        """
        Access localStorage.

        Returns:
            LocalStore instance for localStorage access
        """
        return self._local

    @property
    def session(self) -> SessionStore:
        """
        Access sessionStorage.

        Returns:
            SessionStore instance for sessionStorage access
        """
        return self._session

    async def sync(self) -> None:
        """
        Sync the store cache from the browser.

        Call this method when you need to read values that JavaScript
        may have modified directly in localStorage or sessionStorage.
        After calling sync(), subsequent get() calls will return the
        latest browser values.

        Example:
            ```python
            async def read_js_value(ctx: Context):
                # JS may have set this value directly
                await ctx.store.sync()

                # Now get() returns the fresh browser value
                value = ctx.store.local.get("js_set_key")
                print(f"Value from browser: {value}")
            ```
        """
        await self._ctx._sync_store_from_browser()

    def _load_from_browser(self, data: dict[str, dict[str, str]]) -> None:
        """
        Load data from browser for both storage types.

        Args:
            data: Dictionary with "local" and "session" keys
        """
        if not isinstance(data, dict):
            logger.warning("Ignoring non-dict store payload (got %s)", type(data).__name__)
            return
        if "local" in data:
            self._local._load_from_browser(data["local"])
        if "session" in data:
            self._session._load_from_browser(data["session"])

    def _get_all_pending_updates(self) -> list[dict[str, Any]]:
        """Get pending updates from both stores."""
        return self._local._get_pending_updates() + self._session._get_pending_updates()

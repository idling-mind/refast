"""Redis session store with timeouts, error handling, and optimistic concurrency."""

import copy
import json
import logging
from collections.abc import Callable
from typing import Any

from refast.session.stores.base import SessionConflictError, SessionStore

logger = logging.getLogger(__name__)

try:
    import redis.asyncio as redis
    from redis.exceptions import RedisError

    REDIS_AVAILABLE = True
except ImportError:
    redis = None  # type: ignore[assignment]

    class RedisError(Exception):  # type: ignore[no-redef]
        """Fallback RedisError when redis package is not installed."""

    REDIS_AVAILABLE = False


# Atomic compare-and-swap Lua script for optimistic concurrency control.
# KEYS[1]: Redis session key
# ARGV[1]: expected _version integer (0 means key must not exist or have version 0)
# ARGV[2]: JSON-encoded session payload
# ARGV[3]: TTL in seconds (must be > 0)
_CAS_SET_SCRIPT = """
local expected = tonumber(ARGV[1])
local current_raw = redis.call('GET', KEYS[1])
local current_ver = 0
if current_raw then
    local ok, decoded = pcall(cjson.decode, current_raw)
    if ok and type(decoded) == 'table' and type(decoded['_version']) == 'number' then
        current_ver = decoded['_version']
    end
end
if expected >= 0 and current_ver ~= expected then
    return {0, current_ver}
end
local next_ver = current_ver + 1
local ok_new, new_obj = pcall(cjson.decode, ARGV[2])
if ok_new and type(new_obj) == 'table' then
    new_obj['_version'] = next_ver
    redis.call('SETEX', KEYS[1], tonumber(ARGV[3]), cjson.encode(new_obj))
else
    redis.call('SETEX', KEYS[1], tonumber(ARGV[3]), ARGV[2])
end
return {1, next_ver}
"""


class RedisSessionStore(SessionStore):
    """
    Redis-backed session store.

    Suitable for production with multiple workers. Supports atomic optimistic
    concurrency via a monotonic ``_version`` field checked by a Redis Lua CAS
    script to prevent concurrent read-modify-write lost updates.

    Requires the ``redis`` extra: ``pip install refast[redis]``.

    Example:
        ```python
        store = RedisSessionStore(
            redis_url="redis://localhost:6379/0",
            prefix="refast:session:",
        )

        # Or with existing Redis client
        redis_client = redis.from_url("redis://localhost")
        store = RedisSessionStore(client=redis_client)
        ```

    Attributes:
        prefix: Key prefix for session keys in Redis
        default_ttl: Default time-to-live in seconds
    """

    supports_cas: bool = True

    def __init__(
        self,
        redis_url: str | None = None,
        client: Any = None,
        prefix: str = "refast:session:",
        default_ttl: int = 3600,
        socket_connect_timeout: float = 5.0,
        socket_timeout: float = 5.0,
        health_check_interval: int = 30,
        max_connections: int = 50,
    ):
        """
        Initialize the Redis store.

        Args:
            redis_url: Redis connection URL
            client: Existing Redis client instance
            prefix: Key prefix for session keys
            default_ttl: Default time-to-live in seconds
            socket_connect_timeout: Socket connect timeout in seconds
            socket_timeout: Socket read/write timeout in seconds
            health_check_interval: Connection health check interval in seconds
            max_connections: Maximum connections in pool

        Raises:
            ImportError: If redis is not installed
            ValueError: If neither redis_url nor client is provided
        """
        if not REDIS_AVAILABLE:
            raise ImportError("Redis is not installed. Install with: pip install refast[redis]")

        self._prefix = prefix
        self._default_ttl = default_ttl

        if client is not None:
            self._client = client
            self._owned_client = False
        elif redis_url:
            self._client = redis.from_url(  # type: ignore[union-attr]
                redis_url,
                socket_connect_timeout=socket_connect_timeout,
                socket_timeout=socket_timeout,
                health_check_interval=health_check_interval,
                max_connections=max_connections,
            )
            self._owned_client = True
        else:
            raise ValueError("Either redis_url or client must be provided")

    def _key(self, session_id: str) -> str:
        """
        Generate the Redis key for a session.

        Args:
            session_id: The session identifier

        Returns:
            The full Redis key
        """
        return f"{self._prefix}{session_id}"

    async def get(self, session_id: str) -> dict[str, Any] | None:
        """
        Retrieve session data from Redis.

        Returns None cleanly on missing keys, malformed/corrupted JSON payloads,
        or Redis connection errors.

        Args:
            session_id: The session identifier

        Returns:
            Session data dict or None if not found/invalid
        """
        try:
            raw = await self._client.get(self._key(session_id))
        except RedisError as exc:
            logger.error("Redis error retrieving session %r: %s", session_id, exc)
            return None

        if raw is None:
            return None

        if isinstance(raw, bytes):
            try:
                raw = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                logger.warning("Corrupted UTF-8 payload for session %r: %s", session_id, exc)
                return None

        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError) as exc:
            logger.warning("Malformed JSON payload for session %r: %s", session_id, exc)
            return None

        if not isinstance(parsed, dict):
            logger.warning(
                "Unexpected non-dict session payload (%s) for session %r",
                type(parsed).__name__,
                session_id,
            )
            return None

        return parsed

    async def set(
        self,
        session_id: str,
        data: dict[str, Any],
        ttl: int | None = None,
        *,
        expected_version: int | None = None,
    ) -> None:
        """
        Store session data in Redis.

        If ``ttl <= 0``, deletes the key immediately instead of calling ``SETEX 0``.
        When ``expected_version`` is provided, executes an atomic Redis Lua CAS
        script and raises ``SessionConflictError`` if the stored ``_version``
        does not match.

        Args:
            session_id: The session identifier
            data: The session data dictionary
            ttl: Time-to-live in seconds
            expected_version: Expected monotonic ``_version`` for atomic CAS

        Raises:
            SessionConflictError: If ``expected_version`` does not match stored version
            RedisError: If Redis fails to persist the session
        """
        if ttl is None:
            ttl = self._default_ttl

        ttl_int = int(ttl)
        if ttl_int <= 0:
            await self.delete(session_id)
            return

        key = self._key(session_id)

        if expected_version is not None:
            payload = dict(data)
            serialized = json.dumps(payload)
            try:
                result = await self._client.eval(
                    _CAS_SET_SCRIPT,
                    1,
                    key,
                    int(expected_version),
                    serialized,
                    ttl_int,
                )
            except RedisError as exc:
                logger.error("Redis error during CAS set for session %r: %s", session_id, exc)
                raise

            ok = bool(result[0]) if result else False
            ver = int(result[1]) if result and len(result) > 1 else 0
            if not ok:
                raise SessionConflictError(
                    f"Session {session_id!r} version conflict: "
                    f"expected {expected_version}, found {ver}"
                )
            data["_version"] = ver
            return

        payload = dict(data)
        raw_ver = payload.get("_version", 0)
        current_ver = raw_ver if isinstance(raw_ver, int) and not isinstance(raw_ver, bool) else 0
        next_ver = current_ver + 1
        payload["_version"] = next_ver

        try:
            await self._client.setex(key, ttl_int, json.dumps(payload))
        except RedisError as exc:
            logger.error("Redis error saving session %r: %s", session_id, exc)
            raise

        data["_version"] = next_ver

    async def update(
        self,
        session_id: str,
        updater: Callable[[dict[str, Any] | None], dict[str, Any]],
        ttl: int | None = None,
        max_retries: int = 5,
    ) -> dict[str, Any]:
        """
        Atomically read-modify-write a session using optimistic concurrency retries.

        Args:
            session_id: The session identifier
            updater: Callable receiving current data (or None) and returning updated data
            ttl: Time-to-live in seconds
            max_retries: Maximum number of CAS retry attempts

        Returns:
            The persisted session data dictionary

        Raises:
            SessionConflictError: If contention persists past ``max_retries``
        """
        if max_retries <= 0:
            raise ValueError("max_retries must be a positive integer")

        for attempt in range(max_retries):
            current = await self.get(session_id)
            if isinstance(current, dict):
                raw_ver = current.get("_version", 0)
                expected_version = (
                    raw_ver if isinstance(raw_ver, int) and not isinstance(raw_ver, bool) else 0
                )
                updated = updater(copy.deepcopy(current))
            else:
                expected_version = 0
                updated = updater(None)

            try:
                await self.set(
                    session_id,
                    updated,
                    ttl=ttl,
                    expected_version=expected_version,
                )
                return updated
            except SessionConflictError:
                if attempt == max_retries - 1:
                    raise

        raise SessionConflictError(f"Failed to update session {session_id!r}")

    async def delete(self, session_id: str) -> None:
        """
        Delete a session from Redis.

        Args:
            session_id: The session identifier
        """
        try:
            await self._client.delete(self._key(session_id))
        except RedisError as exc:
            logger.error("Redis error deleting session %r: %s", session_id, exc)

    async def exists(self, session_id: str) -> bool:
        """
        Check if session exists in Redis.

        Args:
            session_id: The session identifier

        Returns:
            True if session exists
        """
        try:
            result = await self._client.exists(self._key(session_id))
            return bool(result and result > 0)
        except RedisError as exc:
            logger.error("Redis error checking existence for session %r: %s", session_id, exc)
            return False

    async def touch(self, session_id: str, ttl: int | None = None) -> bool:
        """
        Extend session TTL.

        Args:
            session_id: The session identifier
            ttl: New time-to-live in seconds

        Returns:
            True if session was touched
        """
        if ttl is None:
            ttl = self._default_ttl

        ttl_int = int(ttl)
        if ttl_int <= 0:
            await self.delete(session_id)
            return False

        try:
            result = await self._client.expire(self._key(session_id), ttl_int)
            return bool(result and result > 0)
        except RedisError as exc:
            logger.error("Redis error touching session %r: %s", session_id, exc)
            return False

    async def close(self) -> None:
        """Close the Redis connection if owned."""
        if self._owned_client:
            aclose = getattr(self._client, "aclose", None)
            if callable(aclose):
                await aclose()
            else:
                await self._client.close()

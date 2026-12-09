"""In-memory session store."""

import asyncio
import copy
import logging
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from refast.session.stores.base import SessionStore

logger = logging.getLogger(__name__)


def _now_utc() -> datetime:
    """Get current UTC time."""
    return datetime.now(UTC)


@dataclass
class MemoryEntry:
    """Entry in the memory store."""

    data: dict[str, Any]
    expires_at: datetime


class MemorySessionStore(SessionStore):
    """
    In-memory session store with bounded LRU capacity and periodic expiration cleanup.

    Best for development and testing. Not suitable for production
    with multiple workers or server restarts.

    Example:
        ```python
        store = MemorySessionStore(default_ttl=3600, max_entries=10_000)

        await store.set("session-123", {"user_id": 1})
        data = await store.get("session-123")
        ```

    Attributes:
        default_ttl: Default time-to-live in seconds
        cleanup_interval: Seconds between cleanup runs
        max_entries: Maximum number of sessions held in memory before LRU eviction
    """

    def __init__(
        self,
        default_ttl: int = 3600,
        cleanup_interval: int = 300,
        max_entries: int = 10_000,
    ):
        """
        Initialize the memory store.

        Args:
            default_ttl: Default time-to-live in seconds
            cleanup_interval: Seconds between cleanup runs
            max_entries: Maximum number of sessions stored in memory
        """
        if max_entries <= 0:
            raise ValueError("max_entries must be a positive integer")
        self._store: OrderedDict[str, MemoryEntry] = OrderedDict()
        self._default_ttl = default_ttl
        self._cleanup_interval = cleanup_interval
        self._max_entries = max_entries
        self._cleanup_task: asyncio.Task[None] | None = None
        self._cleanup_stopped = False
        self._lock = asyncio.Lock()

    def _ensure_cleanup_started(self) -> None:
        """Lazily start the periodic cleanup task if an event loop is running."""
        if self._cleanup_stopped:
            return
        if self._cleanup_task is not None and not self._cleanup_task.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._cleanup_task = loop.create_task(self._cleanup_loop())

    async def start_cleanup(self) -> None:
        """Start the periodic cleanup task."""
        self._cleanup_stopped = False
        if self._cleanup_task is None or self._cleanup_task.done():
            self._cleanup_task = asyncio.create_task(self._cleanup_loop())

    async def stop_cleanup(self) -> None:
        """Stop the periodic cleanup task."""
        self._cleanup_stopped = True
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
            self._cleanup_task = None

    def _purge_expired_locked(self, now: datetime) -> int:
        """Remove all expired entries. Must be called while holding self._lock."""
        expired_ids = [sid for sid, entry in self._store.items() if now >= entry.expires_at]
        for sid in expired_ids:
            del self._store[sid]
        return len(expired_ids)

    async def get(self, session_id: str) -> dict[str, Any] | None:
        """
        Retrieve session data.

        Args:
            session_id: The session identifier

        Returns:
            Deep-copied session data or None if not found/expired
        """
        self._ensure_cleanup_started()
        async with self._lock:
            entry = self._store.get(session_id)
            if entry is None:
                return None

            # Check expiration
            if _now_utc() >= entry.expires_at:
                del self._store[session_id]
                return None

            # Refresh LRU ordering
            self._store.move_to_end(session_id)
            return copy.deepcopy(entry.data)

    async def set(
        self,
        session_id: str,
        data: dict[str, Any],
        ttl: int | None = None,
    ) -> None:
        """
        Store session data.

        Args:
            session_id: The session identifier
            data: The session data
            ttl: Time-to-live in seconds (uses default if not specified)
        """
        self._ensure_cleanup_started()
        if ttl is None:
            ttl = self._default_ttl

        now = _now_utc()
        expires_at = now + timedelta(seconds=ttl)
        stored_copy = copy.deepcopy(data)

        async with self._lock:
            if session_id in self._store:
                self._store[session_id] = MemoryEntry(
                    data=stored_copy,
                    expires_at=expires_at,
                )
                self._store.move_to_end(session_id)
                return

            # Enforce capacity cap: purge expired first, then evict LRU
            if len(self._store) >= self._max_entries:
                self._purge_expired_locked(now)
            while len(self._store) >= self._max_entries:
                self._store.popitem(last=False)

            self._store[session_id] = MemoryEntry(
                data=stored_copy,
                expires_at=expires_at,
            )

    async def delete(self, session_id: str) -> None:
        """
        Delete a session.

        Args:
            session_id: The session identifier
        """
        async with self._lock:
            self._store.pop(session_id, None)

    async def exists(self, session_id: str) -> bool:
        """
        Check if session exists.

        Args:
            session_id: The session identifier

        Returns:
            True if session exists and is not expired
        """
        data = await self.get(session_id)
        return data is not None

    async def touch(self, session_id: str, ttl: int | None = None) -> bool:
        """
        Extend session TTL atomically without modifying data.

        Args:
            session_id: The session identifier
            ttl: New time-to-live in seconds (uses default if not specified)

        Returns:
            True if session existed and was touched
        """
        if ttl is None:
            ttl = self._default_ttl

        now = _now_utc()
        async with self._lock:
            entry = self._store.get(session_id)
            if entry is None:
                return False
            if now >= entry.expires_at:
                del self._store[session_id]
                return False
            entry.expires_at = now + timedelta(seconds=ttl)
            self._store.move_to_end(session_id)
            return True

    async def clear_expired(self) -> int:
        """
        Clear expired sessions.

        Returns:
            Number of sessions cleared
        """
        now = _now_utc()
        async with self._lock:
            return self._purge_expired_locked(now)

    async def clear_all(self) -> None:
        """Clear all sessions (for testing)."""
        async with self._lock:
            self._store.clear()

    def session_count(self) -> int:
        """Get number of sessions (for testing)."""
        return len(self._store)

    async def _cleanup_loop(self) -> None:
        """Periodic cleanup of expired sessions."""
        while True:
            try:
                await asyncio.sleep(self._cleanup_interval)
                await self.clear_expired()
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Error during MemorySessionStore cleanup")

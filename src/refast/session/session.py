"""Session class for accessing session data."""

import copy
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from refast.session.stores.base import SessionConflictError

if TYPE_CHECKING:
    from refast.session.stores.base import SessionStore


def _now_utc() -> datetime:
    """Get current UTC time."""
    return datetime.now(UTC)


def _generate_session_id() -> str:
    """Generate a cryptographically secure 256-bit session identifier."""
    return secrets.token_urlsafe(32)


def _parse_datetime(value: Any, field_name: str) -> datetime:
    """Parse an ISO datetime string or datetime instance safely."""
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    if not isinstance(value, str) or not value:
        raise ValueError(f"Invalid {field_name!r}: expected ISO datetime string")
    try:
        dt = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name!r}: {exc}") from exc
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


@dataclass
class SessionData:
    """
    Raw session data container.

    Attributes:
        id: Unique session identifier (256-bit entropy)
        data: The session key-value data
        created_at: When the session was created
        updated_at: When the session was last updated
        expires_at: When the session expires (None for no expiry)
        version: Monotonic optimistic concurrency version counter
    """

    id: str = field(default_factory=_generate_session_id)
    data: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=_now_utc)
    updated_at: datetime = field(default_factory=_now_utc)
    expires_at: datetime | None = None
    version: int = 0

    def is_expired(self) -> bool:
        """Check if session has expired."""
        if self.expires_at is None:
            return False
        expires = (
            self.expires_at
            if self.expires_at.tzinfo is not None
            else self.expires_at.replace(tzinfo=UTC)
        )
        return _now_utc() > expires

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for storage."""
        return {
            "id": self.id,
            "data": copy.deepcopy(self.data),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "_version": self.version,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SessionData":
        """Create from dictionary, validating structure and deep-copying payload."""
        if not isinstance(d, dict):
            raise ValueError("Session data must be a dictionary")

        session_id = d.get("id")
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("Missing or invalid session 'id'")

        if "created_at" not in d:
            raise ValueError("Missing required field 'created_at'")
        if "updated_at" not in d:
            raise ValueError("Missing required field 'updated_at'")

        created_at = _parse_datetime(d["created_at"], "created_at")
        updated_at = _parse_datetime(d["updated_at"], "updated_at")

        raw_expires = d.get("expires_at")
        expires_at = (
            _parse_datetime(raw_expires, "expires_at") if raw_expires is not None else None
        )

        raw_data = d.get("data", {})
        if raw_data is None:
            raw_data = {}
        if not isinstance(raw_data, dict):
            raise ValueError("Session 'data' field must be a dictionary")

        raw_version = d.get("_version", d.get("version", 0))
        if isinstance(raw_version, bool) or not isinstance(raw_version, int) or raw_version < 0:
            raise ValueError("Session '_version' field must be a non-negative integer")

        return cls(
            id=session_id,
            data=copy.deepcopy(raw_data),
            created_at=created_at,
            updated_at=updated_at,
            expires_at=expires_at,
            version=raw_version,
        )


class Session:
    """
    Session interface for accessing session data.

    Provides a typed interface to session data with automatic
    persistence through the session store.

    Example:
        ```python
        # Simple dict-like access
        ctx.session.set("user_id", 123)
        user_id = ctx.session.get("user_id")

        # Dict-like operations
        ctx.session["key"] = "value"
        value = ctx.session["key"]
        if "key" in ctx.session:
            ctx.session.delete("key")
        ```
    """

    def __init__(
        self,
        session_data: SessionData | None = None,
        store: "SessionStore | None" = None,
        *,
        is_new: bool | None = None,
    ):
        """
        Initialize the session.

        Args:
            session_data: The underlying session data
            store: Optional session store for persistence
            is_new: Whether this session is newly created (not loaded from store)
        """
        self._data = session_data or SessionData()
        self._store = store
        self._is_new = (session_data is None) if is_new is None else is_new
        self._modified = False
        self._destroyed = False
        self._rotated = False
        self._initial_data: dict[str, Any] = copy.deepcopy(self._data.data)

    @property
    def id(self) -> str:
        """Get session ID."""
        return self._data.id

    @property
    def session_id(self) -> str:
        """Get session ID (alias for compatibility)."""
        return self._data.id

    @property
    def created_at(self) -> datetime:
        """Get session creation time."""
        return self._data.created_at

    @property
    def updated_at(self) -> datetime:
        """Get session last update time."""
        return self._data.updated_at

    @property
    def is_modified(self) -> bool:
        """Check if session has been modified (including nested mutable changes)."""
        if self._destroyed:
            return False
        return self._modified or self._data.data != self._initial_data

    @property
    def is_destroyed(self) -> bool:
        """Check if session has been destroyed."""
        return self._destroyed

    @property
    def is_new(self) -> bool:
        """Check if session is newly created and not yet persisted."""
        return self._is_new

    @property
    def is_expired(self) -> bool:
        """Check if session has expired."""
        return self._data.is_expired()

    def get(self, key: str, default: Any = None) -> Any:
        """
        Get a value from the session.

        Args:
            key: The key to look up
            default: Value to return if key not found

        Returns:
            The value or default
        """
        return self._data.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """
        Set a value in the session.

        Args:
            key: The key to set
            value: The value to store
        """
        self._data.data[key] = value
        self._data.updated_at = _now_utc()
        self._modified = True

    def delete(self, key: str) -> None:
        """
        Delete a value from the session.

        Args:
            key: The key to delete
        """
        if key in self._data.data:
            del self._data.data[key]
            self._data.updated_at = _now_utc()
            self._modified = True

    def clear(self) -> None:
        """Clear all session data."""
        self._data.data.clear()
        self._data.updated_at = _now_utc()
        self._modified = True

    def __contains__(self, key: str) -> bool:
        """Check if key exists in session."""
        return key in self._data.data

    def __getitem__(self, key: str) -> Any:
        """Dict-like access."""
        return self._data.data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        """Dict-like assignment."""
        self.set(key, value)

    def __delitem__(self, key: str) -> None:
        """Dict-like deletion."""
        self.delete(key)

    def keys(self) -> list[str]:
        """Get all session keys."""
        return list(self._data.data.keys())

    def values(self) -> list[Any]:
        """Get all session values."""
        return list(self._data.data.values())

    def items(self) -> list[tuple[str, Any]]:
        """Get all session items."""
        return list(self._data.data.items())

    def to_dict(self) -> dict[str, Any]:
        """Convert session data to dictionary."""
        return self._data.to_dict()

    def _compute_effective_ttl(self, ttl: int | None) -> int | None:
        """Compute effective TTL in seconds from expires_at or explicit ttl."""
        if self._data.expires_at is not None:
            expires = (
                self._data.expires_at
                if self._data.expires_at.tzinfo is not None
                else self._data.expires_at.replace(tzinfo=UTC)
            )
            remaining = int((expires - _now_utc()).total_seconds())
            return max(0, remaining)
        return ttl

    async def save(self, ttl: int | None = None) -> None:
        """
        Save session to store.

        Args:
            ttl: Optional time-to-live in seconds (overridden by expires_at if set)
        """
        if self._destroyed:
            return
        if not self._store or not (self.is_modified or self._rotated):
            return

        effective_ttl = self._compute_effective_ttl(ttl)
        self._data.updated_at = _now_utc()

        if getattr(self._store, "supports_cas", False):
            added_or_changed = {
                k: copy.deepcopy(v)
                for k, v in self._data.data.items()
                if k not in self._initial_data or self._initial_data[k] != v
            }
            removed = {k for k in self._initial_data if k not in self._data.data}

            max_attempts = 5
            for attempt in range(max_attempts):
                payload = self._data.to_dict()
                try:
                    if effective_ttl is not None:
                        await self._store.set(  # type: ignore[call-arg]
                            self._data.id,
                            payload,
                            ttl=effective_ttl,
                            expected_version=self._data.version,
                        )
                    else:
                        await self._store.set(  # type: ignore[call-arg]
                            self._data.id,
                            payload,
                            expected_version=self._data.version,
                        )
                    self._data.version = payload.get("_version", self._data.version + 1)
                    break
                except SessionConflictError:
                    if attempt == max_attempts - 1:
                        raise
                    latest_raw = await self._store.get(self._data.id)
                    if latest_raw is not None:
                        latest = SessionData.from_dict(latest_raw)
                        merged = copy.deepcopy(latest.data)
                        for key in removed:
                            merged.pop(key, None)
                        for key, val in added_or_changed.items():
                            merged[key] = copy.deepcopy(val)
                        self._data.data = merged
                        self._data.version = latest.version
                    else:
                        self._data.version = 0
        else:
            payload = self._data.to_dict()
            if effective_ttl is not None:
                await self._store.set(self._data.id, payload, ttl=effective_ttl)
            else:
                await self._store.set(self._data.id, payload)

        self._initial_data = copy.deepcopy(self._data.data)
        self._modified = False
        self._rotated = False
        self._is_new = False

    async def regenerate(self) -> str:
        """
        Rotate the session ID to mitigate session fixation attacks.

        Deletes the old session ID from the store, generates a new 256-bit ID,
        and marks the session as modified and rotated.

        Returns:
            The new session ID
        """
        old_id = self._data.id
        if self._store:
            await self._store.delete(old_id)
        new_id = _generate_session_id()
        self._data.id = new_id
        self._data.updated_at = _now_utc()
        self._data.version = 0
        self._modified = True
        self._rotated = True
        self._destroyed = False
        return new_id

    async def destroy(self) -> None:
        """Destroy the session and prevent it from being re-saved."""
        if self._store:
            await self._store.delete(self._data.id)
        self._data.data.clear()
        self._initial_data = {}
        self._destroyed = True
        self._modified = False
        self._rotated = False

    def set_expiry(self, seconds: int) -> None:
        """
        Set session expiry time.

        Args:
            seconds: Number of seconds until expiry
        """
        self._data.expires_at = _now_utc() + timedelta(seconds=seconds)
        self._modified = True

    def __repr__(self) -> str:
        """Return string representation."""
        return f"Session(id={self.id!r}, keys={self.keys()!r})"

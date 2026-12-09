"""Rate limiting for Refast.

Provides bounded in-memory rate limiting using a sliding window algorithm
to prevent abuse and control API usage.

Example:
    Using RateLimiter:

    ```python
    from refast.security import RateLimiter, rate_limit
    from fastapi import FastAPI, Request

    app = FastAPI()

    # Create a rate limiter (optionally trusting reverse proxies)
    limiter = RateLimiter(
        max_requests=100,
        window_seconds=60,
        trusted_proxies=["10.0.0.0/8", "127.0.0.1"],
        max_entries=10_000,
    )

    # Use as decorator
    @app.post("/api/action")
    @limiter.limit
    async def action(request: Request):
        return {"status": "ok"}

    # Or with custom key function (safe under concurrent requests)
    @app.post("/api/items/{item_id}")
    @limiter.limit(key=lambda r: r.headers.get("API-Key", "anon"))
    async def item_action(item_id: int, request: Request):
        return {"status": "ok"}
    ```
"""

from __future__ import annotations

import asyncio
import ipaddress
import math
from collections import OrderedDict, deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import wraps
from typing import Any

from fastapi import HTTPException, Request
from starlette.requests import HTTPConnection

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def parse_trusted_proxies(trusted_proxies: list[str] | None) -> tuple[IPNetwork, ...]:
    """Parse IP addresses or CIDR strings into ip_network objects."""
    if not trusted_proxies:
        return ()
    networks: list[IPNetwork] = []
    for entry in trusted_proxies:
        stripped = entry.strip()
        if not stripped:
            continue
        networks.append(ipaddress.ip_network(stripped, strict=False))
    return tuple(networks)


def is_trusted_proxy(ip_str: str | None, networks: tuple[IPNetwork, ...]) -> bool:
    """Return True if ``ip_str`` is a valid IP contained in ``networks``."""
    if not ip_str or not networks:
        return False
    try:
        addr = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return False
    return any(addr in net for net in networks)


def _get_header_case_insensitive(headers: Any, name: str) -> str | None:
    """Read a header value from Starlette Headers or a plain dict."""
    if not headers:
        return None
    value = headers.get(name)
    if value is not None:
        return value if isinstance(value, str) else None
    if isinstance(headers, Mapping):
        target = name.lower()
        for k, v in headers.items():
            if isinstance(k, str) and k.lower() == target and isinstance(v, str):
                return v
    return None


def _extract_request(args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any | None:
    """Locate a FastAPI/Starlette Request/HTTPConnection (or request-like mock)."""
    for value in kwargs.values():
        if isinstance(value, HTTPConnection):
            return value
    for arg in args:
        if isinstance(arg, HTTPConnection):
            return arg

    # Fallback for unit tests passing MagicMock/custom request objects
    if "request" in kwargs:
        return kwargs["request"]
    for arg in args:
        if hasattr(arg, "headers") and hasattr(arg, "client"):
            return arg
    return None


@dataclass
class RateLimitConfig:
    """
    Rate limit configuration.

    Attributes:
        max_requests: Maximum number of requests allowed in the window
        window_seconds: Time window in seconds
        key_func: Optional function to extract rate limit key from request
        error_message: Error message when rate limit is exceeded
        trusted_proxies: Optional list of trusted proxy IPs or CIDR ranges
            whose ``X-Forwarded-For`` header may be parsed right-to-left
        max_entries: Maximum number of distinct keys tracked in memory
    """

    max_requests: int = 100
    window_seconds: int = 60
    key_func: Callable[[Any], str] | None = None
    error_message: str = "Rate limit exceeded"
    trusted_proxies: list[str] | None = None
    max_entries: int = 10_000


@dataclass
class RateLimitEntry:
    """
    Tracks requests for a specific key.

    Maintains a deque of request timestamps to implement an O(1) sliding window.

    Attributes:
        requests: Deque of request timestamps in chronological order
    """

    requests: deque[datetime] = field(default_factory=deque)

    def clean_old(self, window: timedelta, now: datetime | None = None) -> None:
        """
        Remove requests outside the time window in O(k) time using popleft.

        Args:
            window: The time window as a timedelta
            now: Optional reference UTC timestamp
        """
        cutoff = (now or datetime.now(UTC)) - window
        while self.requests and self.requests[0] <= cutoff:
            self.requests.popleft()

    def add_request(self, now: datetime | None = None) -> None:
        """Record a new request with current timestamp."""
        self.requests.append(now or datetime.now(UTC))

    def seconds_until_reset(self, window: timedelta, now: datetime | None = None) -> int:
        """
        Compute seconds until the oldest request in the window expires.

        Args:
            window: The time window as a timedelta
            now: Optional reference UTC timestamp

        Returns:
            Positive integer number of seconds until at least one slot frees up
        """
        window_secs = max(1, math.ceil(window.total_seconds()))
        if not self.requests:
            return window_secs
        current = now or datetime.now(UTC)
        elapsed = (current - self.requests[0]).total_seconds()
        remaining = window.total_seconds() - elapsed
        return min(window_secs, max(1, math.ceil(remaining)))

    @property
    def count(self) -> int:
        """Current request count in the window."""
        return len(self.requests)


class RateLimiter:
    """
    Bounded in-memory rate limiter using a sliding window algorithm.

    Limits requests per client based on peer IP address (or ``X-Forwarded-For``
    parsed right-to-left ONLY when the peer IP is in ``trusted_proxies``) or
    a custom key function. Concurrency-safe using an asyncio lock.

    Args:
        max_requests: Maximum requests allowed in window
        window_seconds: Time window in seconds
        key_func: Optional function to extract key from request
        trusted_proxies: Optional list of trusted proxy IPs or CIDR blocks
        max_entries: Maximum distinct keys held in memory (LRU + expired eviction)
    """

    def __init__(
        self,
        max_requests: int = 100,
        window_seconds: int = 60,
        key_func: Callable[[Any], str] | None = None,
        trusted_proxies: list[str] | None = None,
        max_entries: int = 10_000,
    ):
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        if max_requests < 0:
            raise ValueError("max_requests must be non-negative")

        self.config = RateLimitConfig(
            max_requests=max_requests,
            window_seconds=window_seconds,
            key_func=key_func,
            trusted_proxies=list(trusted_proxies) if trusted_proxies is not None else None,
            max_entries=max_entries,
        )
        self._trusted_networks: tuple[IPNetwork, ...] = parse_trusted_proxies(trusted_proxies)
        self._entries: OrderedDict[str, RateLimitEntry] = OrderedDict()
        self._lock = asyncio.Lock()

    def _get_key(
        self,
        request: Any,
        key_func: Callable[[Any], str] | None = None,
    ) -> str:
        """
        Get the rate limit key for a request or WebSocket connection.

        Uses ``key_func`` (or ``self.config.key_func``) if provided, otherwise
        extracts the peer IP address. Only parses ``X-Forwarded-For`` right-to-left
        when ``request.client.host`` belongs to ``trusted_proxies``.

        Args:
            request: The incoming Request or WebSocket connection
            key_func: Optional per-call key extraction function override

        Returns:
            Rate limit key string
        """
        effective_key_func = key_func if key_func is not None else self.config.key_func
        if effective_key_func is not None:
            key = effective_key_func(request)
            return str(key) if key is not None else "unknown"

        client = getattr(request, "client", None)
        peer_host = getattr(client, "host", None) if client is not None else None
        if not isinstance(peer_host, str) or not peer_host:
            return "unknown"

        # Only honor X-Forwarded-For if the direct peer is a configured trusted proxy
        if self._trusted_networks and is_trusted_proxy(peer_host, self._trusted_networks):
            forwarded = _get_header_case_insensitive(
                getattr(request, "headers", None), "X-Forwarded-For"
            )
            if forwarded:
                hops = [part.strip() for part in forwarded.split(",") if part.strip()]
                for hop in reversed(hops):
                    if not is_trusted_proxy(hop, self._trusted_networks):
                        return hop
                if hops:
                    return hops[0]

        return peer_host

    def _evict_if_needed(self, window: timedelta, now: datetime) -> None:
        """Evict expired entries first, then LRU entries, to respect max_entries."""
        max_entries = self.config.max_entries
        if len(self._entries) < max_entries:
            return

        # First pass: drop expired entries from oldest keys (bounded work)
        expired_keys: list[str] = []
        checked = 0
        max_scan = min(len(self._entries), 64)
        for existing_key, existing_entry in self._entries.items():
            existing_entry.clean_old(window, now=now)
            if existing_entry.count == 0:
                expired_keys.append(existing_key)
            checked += 1
            if checked >= max_scan and len(self._entries) - len(expired_keys) < max_entries:
                break

        for expired_key in expired_keys:
            self._entries.pop(expired_key, None)

        # Fallback: evict least-recently-used entries until below cap
        while len(self._entries) >= max_entries:
            self._entries.popitem(last=False)

    async def is_allowed(
        self,
        request: Request | HTTPConnection,
        key_func: Callable[[Any], str] | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        """
        Check if a request is allowed under the rate limit.

        Args:
            request: The incoming Request or WebSocket connection
            key_func: Optional per-call key function override (thread/async-safe)

        Returns:
            Tuple of ``(allowed, info)`` where ``info`` contains:
            - ``limit``: Maximum requests allowed
            - ``remaining``: Requests remaining in window
            - ``reset``: Accurate seconds until the oldest request in the window expires
        """
        key = self._get_key(request, key_func=key_func)
        window = timedelta(seconds=self.config.window_seconds)

        async with self._lock:
            now = datetime.now(UTC)

            if key in self._entries:
                entry = self._entries[key]
                self._entries.move_to_end(key)
                entry.clean_old(window, now=now)
            else:
                self._evict_if_needed(window, now=now)
                entry = RateLimitEntry()
                self._entries[key] = entry

            if entry.count >= self.config.max_requests:
                info = {
                    "limit": self.config.max_requests,
                    "remaining": 0,
                    "reset": entry.seconds_until_reset(window, now=now),
                }
                if entry.count == 0:
                    self._entries.pop(key, None)
                return False, info

            entry.add_request(now=now)
            info = {
                "limit": self.config.max_requests,
                "remaining": max(0, self.config.max_requests - entry.count),
                "reset": entry.seconds_until_reset(window, now=now),
            }
            return True, info

    def limit(
        self,
        func: Callable[..., Any] | None = None,
        *,
        key: Callable[[Any], str] | None = None,
    ) -> Callable[..., Any]:
        """
        Decorator to rate limit an endpoint.

        Can be used with or without arguments, and works regardless of where
        ``request: Request`` appears in the FastAPI route signature:

            @limiter.limit
            async def endpoint(item_id: int, request: Request): ...

            @limiter.limit(key=lambda r: r.headers.get("API-Key", "anon"))
            async def endpoint(request: Request): ...

        Args:
            func: The function to wrap (when used without parentheses)
            key: Optional custom key function for this endpoint

        Returns:
            Decorated function or decorator
        """

        def decorator(f: Callable[..., Any]) -> Callable[..., Any]:
            @wraps(f)
            async def wrapper(*args: Any, **kwargs: Any) -> Any:
                request = _extract_request(args, kwargs)
                if request is None:
                    raise HTTPException(
                        status_code=500,
                        detail="RateLimiter could not locate Request argument",
                    )

                allowed, info = await self.is_allowed(request, key_func=key)

                if not allowed:
                    raise HTTPException(
                        status_code=429,
                        detail=self.config.error_message,
                        headers={
                            "X-RateLimit-Limit": str(info["limit"]),
                            "X-RateLimit-Remaining": str(info["remaining"]),
                            "X-RateLimit-Reset": str(info["reset"]),
                            "Retry-After": str(info["reset"]),
                        },
                    )

                return await f(*args, **kwargs)

            return wrapper

        if func is not None:
            return decorator(func)
        return decorator

    async def clear(self) -> None:
        """Clear all rate limit entries."""
        async with self._lock:
            self._entries.clear()

    async def get_stats(self) -> dict[str, Any]:
        """
        Get current rate limiter statistics.

        Returns:
            Dictionary with:
            - total_keys: Number of tracked keys
            - max_entries: Configured maximum entry cap
            - entries: Dictionary of key -> request count
        """
        async with self._lock:
            return {
                "total_keys": len(self._entries),
                "max_entries": self.config.max_entries,
                "entries": {k: v.count for k, v in self._entries.items()},
            }


def rate_limit(
    max_requests: int = 100,
    window_seconds: int = 60,
    *,
    key_func: Callable[[Any], str] | None = None,
    trusted_proxies: list[str] | None = None,
    max_entries: int = 10_000,
) -> Callable[..., Any]:
    """
    Simple rate limit decorator factory.

    Creates a new RateLimiter for each decorated function.
    For shared rate limiting across endpoints, use RateLimiter class directly.

    Args:
        max_requests: Maximum requests allowed in window
        window_seconds: Time window in seconds
        key_func: Optional custom key extractor
        trusted_proxies: Optional list of trusted proxy IPs or CIDR ranges
        max_entries: Maximum distinct keys tracked in memory

    Returns:
        Decorator function
    """
    limiter = RateLimiter(
        max_requests=max_requests,
        window_seconds=window_seconds,
        key_func=key_func,
        trusted_proxies=trusted_proxies,
        max_entries=max_entries,
    )
    return limiter.limit

"""Canonical WebSocket Origin validation and host/origin normalization helpers."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import urlsplit


def normalize_origin(origin: str, *, allow_trailing_slash: bool = False) -> str | None:
    """Normalize an HTTP/HTTPS origin to ``scheme://host[:port]``.

    Returns ``None`` for invalid, non-HTTP(S), ``"null"``, or origins containing
    paths (other than an optional trailing slash when ``allow_trailing_slash=True``),
    query strings, fragments, or userinfo credentials.
    """
    if not isinstance(origin, str):
        return None
    raw = origin.strip()
    if not raw or raw.lower() == "null":
        return None
    if allow_trailing_slash and raw.endswith("/"):
        raw = raw[:-1]

    try:
        parsed = urlsplit(raw)
    except ValueError:
        return None

    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        return None
    if parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
        return None

    hostname = parsed.hostname
    if not hostname:
        return None

    try:
        port = parsed.port
    except ValueError:
        return None

    host_str = f"[{hostname.lower()}]" if ":" in hostname else hostname.lower()
    if port is None or (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        return f"{scheme}://{host_str}"
    return f"{scheme}://{host_str}:{port}"


def normalize_host(host_header: str, scheme: str) -> str | None:
    """Normalize a request ``Host`` header for comparison against a normalized Origin.

    Args:
        host_header: Raw ``Host`` header value (e.g. ``"example.com:443"`` or ``"[::1]:8000"``).
        scheme: Expected HTTP scheme (``"http"`` or ``"https"``).

    Returns:
        Normalized ``host[:port]`` string (with default ports stripped) or ``None`` if invalid.
    """
    if not isinstance(host_header, str) or not isinstance(scheme, str):
        return None
    raw_host = host_header.strip()
    norm_scheme = scheme.lower()
    if not raw_host or norm_scheme not in ("http", "https"):
        return None

    normalized = normalize_origin(f"{norm_scheme}://{raw_host}")
    if normalized is None:
        return None
    return normalized.split("://", 1)[1]


def _get_header(headers: Mapping[str, str] | Any | None, name: str) -> str | None:
    """Retrieve a header case-insensitively from Starlette ``Headers`` or a plain mapping."""
    if headers is None:
        return None

    # Fast path for Starlette Headers or exact lowercase key match
    if hasattr(headers, "get"):
        value = headers.get(name)
        if value is not None:
            return str(value)

    # Case-insensitive fallback for plain dicts (e.g. {"Origin": "...", "Host": "..."})
    if isinstance(headers, Mapping):
        target = name.lower()
        for key, value in headers.items():
            if isinstance(key, str) and key.lower() == target:
                return None if value is None else str(value)
    return None


def validate_websocket_origin(
    headers: Mapping[str, str] | Any | None,
    allowed_origins: Iterable[str] | None = None,
    *,
    require_origin: bool = False,
    scheme: str | None = None,
    fallback_host: str | None = None,
) -> bool:
    """Validate a WebSocket handshake ``Origin`` header against CSWSH.

    Args:
        headers: Request headers mapping (e.g. Starlette ``Headers`` or plain ``dict``).
        allowed_origins:
            - ``None``: enforce same-origin matching the request ``Host`` header.
            - Iterable containing ``"*"``: explicitly allow all origins.
            - Iterable of origin strings: exact normalized match against the allowlist.
        require_origin: If ``True``, reject requests missing an ``Origin`` header
            (unless ``"*"`` is in ``allowed_origins``). Defaults to ``False``.
        scheme: Optional ASGI/HTTP scheme (``"ws"``, ``"wss"``, ``"http"``, ``"https"``)
            used to verify scheme alignment during same-origin checks.
        fallback_host: Optional fallback ``host[:port]`` if ``Host`` header is absent.

    Returns:
        ``True`` if the WebSocket upgrade is permitted, ``False`` otherwise.
    """
    allowed_list: list[str] | None = list(allowed_origins) if allowed_origins is not None else None
    if allowed_list is not None and "*" in allowed_list:
        return True

    origin = _get_header(headers, "origin")
    if origin is None:
        return not require_origin

    normalized_origin = normalize_origin(origin)
    if normalized_origin is None:
        return False

    if allowed_list is not None:
        normalized_allowed = {
            norm
            for entry in allowed_list
            if entry != "*"
            and (norm := normalize_origin(entry, allow_trailing_slash=True)) is not None
        }
        return normalized_origin in normalized_allowed

    host = _get_header(headers, "host") or fallback_host
    if not host:
        return False

    origin_scheme, _, origin_netloc = normalized_origin.partition("://")
    if scheme is not None:
        norm_scheme = scheme.lower()
        if norm_scheme in ("https", "wss") and origin_scheme != "https":
            return False
        if norm_scheme in ("http", "ws") and origin_scheme != "http":
            return False

    normalized_host = normalize_host(str(host), origin_scheme)
    return normalized_host is not None and origin_netloc == normalized_host


def validate_websocket_request_origin(
    websocket: Any,
    allowed_origins: Iterable[str] | None = None,
    *,
    require_origin: bool = False,
) -> bool:
    """Validate the ``Origin`` header on a FastAPI/Starlette ``WebSocket`` object."""
    headers = getattr(websocket, "headers", None)

    scope = getattr(websocket, "scope", None)
    scheme: str | None = None
    if isinstance(scope, dict):
        raw_scheme = scope.get("scheme")
        if isinstance(raw_scheme, str) and raw_scheme:
            scheme = raw_scheme

    fallback_host: str | None = None
    url = getattr(websocket, "url", None)
    raw_netloc = getattr(url, "netloc", None)
    if isinstance(raw_netloc, str) and raw_netloc:
        fallback_host = raw_netloc

    return validate_websocket_origin(
        headers,
        allowed_origins,
        require_origin=require_origin,
        scheme=scheme,
        fallback_host=fallback_host,
    )

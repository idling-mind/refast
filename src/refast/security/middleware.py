"""Pure-ASGI security middleware for Refast.

Provides a combined ASGI middleware that handles both HTTP and WebSocket scopes:
- Per-request cryptographic CSP nonce generation (stored in ``scope["state"]["csp_nonce"]``)
- CSRF protection with double-submit cookie pattern (without rotating valid cookies on GET)
- Bounded sliding-window rate limiting for HTTP and WebSocket upgrades
- WebSocket Origin enforcement (same-origin by default or explicit allowlist)
- Modern security headers (CSP, HTTPS-only HSTS, X-Content-Type-Options,
  X-Frame-Options aligned with CSP ``frame-ancestors``, X-XSS-Protection: 0,
  Referrer-Policy, Permissions-Policy)

Example:
    Using SecurityMiddleware:

    ```python
    from fastapi import FastAPI
    from refast.security import SecurityMiddleware, ContentSecurityPolicy

    app = FastAPI()

    app.add_middleware(
        SecurityMiddleware,
        secret_key="your-strong-random-secret-key-at-least-32-bytes",
        rate_limit=100,
        rate_limit_window=60,
        trusted_proxies=["10.0.0.0/8"],
    )
    ```
"""

from __future__ import annotations

import secrets
from collections.abc import Iterable
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import HTTPConnection, Request
from starlette.responses import Response

from refast.security.csp import ContentSecurityPolicy
from refast.security.csrf import CSRFConfig, CSRFProtection
from refast.security.rate_limit import (
    IPNetwork,
    RateLimiter,
    is_trusted_proxy,
    parse_trusted_proxies,
)

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

_MAX_CSRF_FORM_BODY_BYTES = 65_536


def _normalize_origin(origin: str, *, allow_trailing_slash: bool = False) -> str | None:
    """Normalize an HTTP/HTTPS origin to ``scheme://host[:port]`` or return None if invalid."""
    if not isinstance(origin, str):
        return None
    raw = origin.strip()
    if not raw or raw.lower() == "null":
        return None
    if allow_trailing_slash and raw.endswith("/"):
        raw = raw[:-1]

    parsed = urlsplit(raw)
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


def _is_path_exempt(path: str, exempt_paths: frozenset[str]) -> bool:
    """Return True if ``path`` matches an exact path or wildcard prefix in ``exempt_paths``."""
    if not exempt_paths:
        return False
    if path in exempt_paths:
        return True
    for pattern in exempt_paths:
        if pattern.endswith("*") and path.startswith(pattern[:-1]):
            return True
    return False


class SecurityMiddleware:
    """
    Pure-ASGI combined security middleware for Refast applications.

    Handles both ``http`` and ``websocket`` ASGI scopes without buffering
    streaming HTTP responses or bypassing WebSocket handshakes.

    Args:
        app: The ASGI application
        secret_key: Secret key for CSRF token signing
        csrf_enabled: Enable CSRF protection (default: True)
        csrf_config: Custom CSRF configuration
        rate_limit_enabled: Enable rate limiting (default: True)
        rate_limit: Max requests per window (default: 100)
        rate_limit_window: Window size in seconds (default: 60)
        csp: Custom Content Security Policy configuration (None = default Refast CSP
            with per-request cryptographic nonce and frame-ancestors aligned to X-Frame-Options)
        hsts_enabled: Enable HSTS header on HTTPS requests (default: True)
        hsts_max_age: HSTS max-age in seconds (default: 1 year)
        hsts_include_subdomains: Include ``includeSubDomains`` in HSTS (default: True)
        hsts_preload: Include ``preload`` in HSTS (default: False)
        x_content_type_options: Enable ``X-Content-Type-Options: nosniff`` (default: True)
        x_frame_options: ``X-Frame-Options`` value (default: ``"DENY"``; ``""`` disables)
        x_xss_protection: Emit ``X-XSS-Protection: 0`` when True, omit when False (default: True)
        trusted_proxies: Optional list of trusted reverse proxy IPs or CIDRs for
            ``X-Forwarded-For`` and ``X-Forwarded-Proto`` validation
        allowed_origins: WebSocket allowed origins (``None`` = enforce same-origin matching
            request ``Host``; ``["*"]`` = allow all; list of origins = exact match)
        require_ws_origin: If True, reject WebSocket upgrades missing an ``Origin`` header
            (default: False; browsers always send ``Origin``)
        csrf_exempt_paths: Paths (or ``prefix*`` patterns) exempt from CSRF validation
        rate_limit_exempt_paths: Paths (or ``prefix*`` patterns) exempt from rate limiting
        rate_limit_max_entries: Max tracked keys in the in-memory rate limiter (default: 10_000)
    """

    def __init__(
        self,
        app: ASGIApp,
        secret_key: str,
        csrf_enabled: bool = True,
        csrf_config: CSRFConfig | None = None,
        rate_limit_enabled: bool = True,
        rate_limit: int = 100,
        rate_limit_window: int = 60,
        csp: ContentSecurityPolicy | None = None,
        hsts_enabled: bool = True,
        hsts_max_age: int = 31536000,
        hsts_include_subdomains: bool = True,
        hsts_preload: bool = False,
        x_content_type_options: bool = True,
        x_frame_options: str = "DENY",
        x_xss_protection: bool = True,
        trusted_proxies: list[str] | None = None,
        allowed_origins: list[str] | None = None,
        require_ws_origin: bool = False,
        csrf_exempt_paths: Iterable[str] | None = None,
        rate_limit_exempt_paths: Iterable[str] | None = None,
        rate_limit_max_entries: int = 10_000,
    ) -> None:
        self.app = app
        self.secret_key = secret_key

        # Trusted proxy networks (shared by rate limiter, HSTS, and WS origin checks)
        self.trusted_proxies: list[str] | None = (
            list(trusted_proxies) if trusted_proxies is not None else None
        )
        self._trusted_networks: tuple[IPNetwork, ...] = parse_trusted_proxies(trusted_proxies)

        # CSRF protection
        self.csrf_enabled = csrf_enabled
        self.csrf: CSRFProtection | None = (
            CSRFProtection(secret_key, csrf_config) if csrf_enabled else None
        )
        self.csrf_exempt_paths: frozenset[str] = frozenset(csrf_exempt_paths or ())

        # Rate limiting
        self.rate_limit_enabled = rate_limit_enabled
        self.rate_limiter: RateLimiter | None = (
            RateLimiter(
                max_requests=rate_limit,
                window_seconds=rate_limit_window,
                trusted_proxies=trusted_proxies,
                max_entries=rate_limit_max_entries,
            )
            if rate_limit_enabled
            else None
        )
        self.rate_limit_exempt_paths: frozenset[str] = frozenset(rate_limit_exempt_paths or ())

        # Security headers configuration
        self.hsts_enabled = hsts_enabled
        self.hsts_max_age = hsts_max_age
        self.hsts_include_subdomains = hsts_include_subdomains
        self.hsts_preload = hsts_preload
        self.x_content_type_options = x_content_type_options
        self.x_frame_options = x_frame_options
        self.x_xss_protection = x_xss_protection

        # Content Security Policy
        self._custom_csp = csp is not None
        self.csp: ContentSecurityPolicy = csp if csp is not None else self._build_default_csp()

        # WebSocket origin enforcement
        self.allowed_origins: list[str] | None = (
            list(allowed_origins) if allowed_origins is not None else None
        )
        self._allow_all_origins: bool = (
            self.allowed_origins is not None and "*" in self.allowed_origins
        )
        self._normalized_allowed_origins: frozenset[str] = frozenset(
            norm
            for o in (self.allowed_origins or ())
            if o != "*"
            and (norm := _normalize_origin(o, allow_trailing_slash=True)) is not None
        )
        self.require_ws_origin = require_ws_origin

    def _build_default_csp(self, nonce: str | None = None) -> ContentSecurityPolicy:
        """Build the default Refast CSP aligned with ``x_frame_options``."""
        policy = ContentSecurityPolicy.for_refast(nonce=nonce)
        xfo = (self.x_frame_options or "").strip().upper()
        if xfo == "DENY":
            policy.frame_ancestors = ["'none'"]
        elif xfo == "SAMEORIGIN":
            policy.frame_ancestors = ["'self'"]
        return policy

    def _csp_for_request(self, nonce: str) -> ContentSecurityPolicy:
        """Build the per-request CSP policy containing the generated nonce."""
        if self._custom_csp:
            return self.csp.with_nonce(nonce)
        return self._build_default_csp(nonce=nonce)

    def _is_https(self, scope: Scope) -> bool:
        """Return True if the request arrived over HTTPS/WSS or via a trusted HTTPS proxy."""
        scheme = str(scope.get("scheme") or "").lower()
        if scheme in ("https", "wss"):
            return True

        if self._trusted_networks:
            client = scope.get("client")
            peer_host = client[0] if client and len(client) >= 1 else None
            if is_trusted_proxy(peer_host, self._trusted_networks):
                forwarded_proto = Headers(scope=scope).get("x-forwarded-proto", "")
                if forwarded_proto:
                    first_proto = forwarded_proto.split(",")[0].strip().lower()
                    if first_proto in ("https", "wss"):
                        return True
        return False

    def _is_ws_origin_allowed(self, scope: Scope) -> bool:
        """Validate WebSocket ``Origin`` header against ``allowed_origins`` or same-origin."""
        if self._allow_all_origins:
            return True

        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if origin is None:
            return not self.require_ws_origin

        normalized_origin = _normalize_origin(origin)
        if normalized_origin is None:
            return False

        if self.allowed_origins is not None:
            return normalized_origin in self._normalized_allowed_origins

        host = headers.get("host")
        if not host:
            return False
        expected_scheme = "https" if self._is_https(scope) else "http"
        expected_origin = _normalize_origin(f"{expected_scheme}://{host}")
        return expected_origin is not None and normalized_origin == expected_origin

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """ASGI entry point supporting both ``http`` and ``websocket`` scopes."""
        scope_type = scope["type"]
        if scope_type == "http":
            await self._handle_http(scope, receive, send)
        elif scope_type == "websocket":
            await self._handle_websocket(scope, receive, send)
        else:
            await self.app(scope, receive, send)

    async def _handle_websocket(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Enforce Origin and rate limits on WebSocket handshakes before forwarding."""
        if not self._is_ws_origin_allowed(scope):
            await send({"type": "websocket.close", "code": 1008, "reason": "Origin not allowed"})
            return

        path = scope.get("path", "")
        if (
            self.rate_limit_enabled
            and self.rate_limiter
            and not _is_path_exempt(path, self.rate_limit_exempt_paths)
        ):
            conn = HTTPConnection(scope)
            allowed, _info = await self.rate_limiter.is_allowed(conn)
            if not allowed:
                await send(
                    {"type": "websocket.close", "code": 4429, "reason": "Rate limit exceeded"}
                )
                return

        await self.app(scope, receive, send)

    async def _handle_http(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Process HTTP requests with CSP nonce, rate limiting, CSRF, and security headers."""
        nonce = secrets.token_urlsafe(16)
        scope.setdefault("state", {})["csp_nonce"] = nonce

        request = Request(scope)
        path = scope.get("path", "")

        # 1. Rate limiting check
        if (
            self.rate_limit_enabled
            and self.rate_limiter
            and not _is_path_exempt(path, self.rate_limit_exempt_paths)
        ):
            allowed, info = await self.rate_limiter.is_allowed(request)
            if not allowed:
                response = Response(
                    content="Rate limit exceeded",
                    status_code=429,
                    headers={
                        "Retry-After": str(info["reset"]),
                        "X-RateLimit-Limit": str(info["limit"]),
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(info["reset"]),
                    },
                )
                self._add_security_headers(response.headers, scope=scope, csp_nonce=nonce)
                await response(scope, receive, send)
                return

        # 2. CSRF validation check
        receive_to_pass = receive
        session_id = (
            self.csrf._extract_session_id(request)
            if (self.csrf_enabled and self.csrf)
            else None
        )

        if (
            self.csrf_enabled
            and self.csrf
            and not _is_path_exempt(path, self.csrf_exempt_paths)
            and request.method.upper() not in self.csrf.config.safe_methods
        ):
            csrf_request = request
            # Only read/replay small URL-encoded form bodies if no CSRF header was supplied
            if not self.csrf.get_token_from_request(request):
                content_type = (request.headers.get("content-type") or "").lower()
                if "application/x-www-form-urlencoded" in content_type:
                    body, receive_to_pass = await self._buffer_and_replay_body(
                        receive, max_bytes=_MAX_CSRF_FORM_BODY_BYTES
                    )
                    if body is not None:
                        csrf_request = Request(scope, self._make_single_body_receive(body))

            if not await self.csrf.validate_request(csrf_request, session_id=session_id):
                response = Response(
                    content="CSRF validation failed",
                    status_code=403,
                )
                self._add_security_headers(response.headers, scope=scope, csp_nonce=nonce)
                await response(scope, receive_to_pass, send)
                return

        # 3. Determine whether a CSRF cookie should be issued on GET
        # Only set a new cookie if the request does NOT already have a valid non-expired one
        # (prevents concurrent-GET cookie rotation races causing 403s).
        should_set_csrf_cookie = False
        if self.csrf_enabled and self.csrf and request.method.upper() == "GET":
            existing_cookie = request.cookies.get(self.csrf.config.cookie_name)
            if not (
                existing_cookie
                and self.csrf.validate_token(existing_cookie, session_id=session_id)
            ):
                should_set_csrf_cookie = True

        # 4. Wrap send to inject security headers and optional CSRF cookie on response start
        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                self._add_security_headers(headers, scope=scope, csp_nonce=nonce)
                if self.csrf_enabled and self.csrf is not None:
                    post_session_id = self.csrf._extract_session_id(request)
                    if should_set_csrf_cookie or (
                        request.method.upper() == "GET" and post_session_id != session_id
                    ):
                        self._append_csrf_cookie(headers, session_id=post_session_id)
            await send(message)

        await self.app(scope, receive_to_pass, send_wrapper)

    @staticmethod
    def _make_single_body_receive(body: bytes) -> Receive:
        """Create an ASGI receive callable that yields ``body`` once."""
        sent = False

        async def _receive() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.request", "body": b"", "more_body": False}

        return _receive

    @staticmethod
    async def _buffer_and_replay_body(
        receive: Receive,
        *,
        max_bytes: int,
    ) -> tuple[bytes | None, Receive]:
        """Buffer up to ``max_bytes`` from ``receive`` and return a replayable receive."""
        chunks: list[bytes] = []
        total = 0
        more_body = True
        overflowed = False

        while more_body:
            message = await receive()
            if message["type"] != "http.request":
                break
            chunk = message.get("body", b"")
            chunks.append(chunk)
            total += len(chunk)
            more_body = bool(message.get("more_body", False))
            if total > max_bytes:
                overflowed = True
                break

        buffered_chunks = list(chunks)

        async def replay_receive() -> Message:
            if buffered_chunks:
                next_chunk = buffered_chunks.pop(0)
                return {
                    "type": "http.request",
                    "body": next_chunk,
                    "more_body": bool(buffered_chunks) or more_body,
                }
            if more_body:
                return await receive()
            return {"type": "http.request", "body": b"", "more_body": False}

        if overflowed:
            return None, replay_receive
        return b"".join(chunks), replay_receive

    def _append_csrf_cookie(
        self,
        headers: MutableHeaders,
        *,
        session_id: str | None = None,
    ) -> None:
        """Generate a CSRF token and append its ``Set-Cookie`` header."""
        if self.csrf is None:
            return
        temp_response = Response()
        self.csrf.set_cookie(temp_response, session_id=session_id)
        for cookie_header in temp_response.headers.getlist("set-cookie"):
            headers.append("set-cookie", cookie_header)

    def _add_security_headers(
        self,
        headers: MutableHeaders,
        *,
        scope: Scope,
        csp_nonce: str,
    ) -> None:
        """
        Add security headers to the response.

        Adds:
        - Content-Security-Policy (with per-request nonce)
        - Strict-Transport-Security (HTTPS or trusted HTTPS proxy only)
        - X-Content-Type-Options: nosniff
        - X-Frame-Options (aligned with default CSP frame-ancestors)
        - X-XSS-Protection: 0 (when enabled; omitted when disabled)
        - Referrer-Policy
        - Permissions-Policy
        """
        # Content Security Policy (preserve explicit route-level CSP such as "sandbox")
        if "content-security-policy" not in headers:
            headers["Content-Security-Policy"] = self._csp_for_request(csp_nonce).to_header()

        # HSTS (HTTP Strict Transport Security) — emit ONLY over HTTPS
        if self.hsts_enabled and self._is_https(scope):
            hsts_parts = [f"max-age={self.hsts_max_age}"]
            if self.hsts_include_subdomains:
                hsts_parts.append("includeSubDomains")
            if self.hsts_preload:
                hsts_parts.append("preload")
            headers["Strict-Transport-Security"] = "; ".join(hsts_parts)

        # X-Content-Type-Options
        if self.x_content_type_options:
            headers["X-Content-Type-Options"] = "nosniff"

        # X-Frame-Options
        if self.x_frame_options:
            headers["X-Frame-Options"] = self.x_frame_options

        # X-XSS-Protection: 0 disables legacy buggy browser XSS auditors (never 1; mode=block)
        if self.x_xss_protection:
            headers["X-XSS-Protection"] = "0"

        # Referrer Policy
        headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # Permissions Policy
        headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"

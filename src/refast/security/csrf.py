"""CSRF protection for Refast.

Provides Cross-Site Request Forgery protection using double-submit cookie pattern
with HMAC-SHA256 signed tokens and optional session ID binding.

Example:
    Using CSRFProtection:

    ```python
    from refast.security import CSRFProtection, CSRFConfig

    # Create with default config
    csrf = CSRFProtection(secret_key="your-strong-random-secret-key-at-least-32-bytes")

    # Or with custom config
    config = CSRFConfig(
        token_expiry=7200,  # 2 hours
        cookie_name="csrf_token",
        header_name="X-CSRF-Token",
    )
    csrf = CSRFProtection(
        secret_key="your-strong-random-secret-key-at-least-32-bytes",
        config=config,
    )

    # Generate token (optionally bound to a session ID)
    token = csrf.generate_token(session_id="sess-123")

    # Validate token
    if csrf.validate_token(token, session_id="sess-123"):
        print("Token is valid")

    # Use decorator for endpoints
    @app.post("/items/{item_id}")
    @csrf_protect(csrf)
    async def submit(item_id: int, request: Request):
        # Protected endpoint
        pass
    ```
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
import warnings
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import wraps
from typing import Any

from fastapi import HTTPException, Request
from starlette.requests import Request as StarletteRequest
from starlette.responses import Response

_MIN_RECOMMENDED_KEY_BYTES = 16
_MAX_CLOCK_SKEW_SECONDS = 60


def _extract_request(args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any | None:
    """Locate a FastAPI/Starlette Request (or request-like mock) in *args / **kwargs."""
    for value in kwargs.values():
        if isinstance(value, StarletteRequest):
            return value
    for arg in args:
        if isinstance(arg, StarletteRequest):
            return arg

    # Fallback for unit tests passing MagicMock/custom request objects
    if "request" in kwargs:
        return kwargs["request"]
    for arg in args:
        if hasattr(arg, "headers") and hasattr(arg, "method"):
            return arg
    return None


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


@dataclass
class CSRFConfig:
    """
    Configuration for CSRF protection.

    Attributes:
        token_expiry: Token expiration time in seconds (default: 3600 = 1 hour)
        cookie_name: Name of the CSRF cookie (default: "csrf_token")
        cookie_path: Path attribute for the CSRF cookie (default: "/")
        cookie_secure: Whether cookie requires HTTPS (default: True)
        cookie_httponly: Whether cookie is HTTP only (default: False, needed for JS access)
        cookie_samesite: SameSite policy for cookie (default: "lax")
        header_name: Name of the CSRF header (default: "X-CSRF-Token")
        form_field_name: Name of the CSRF form field (default: "csrf_token")
        safe_methods: HTTP methods that don't require CSRF validation
    """

    token_expiry: int = 3600
    cookie_name: str = "csrf_token"
    cookie_path: str = "/"
    cookie_secure: bool = True
    cookie_httponly: bool = False  # Must be False for JS to read the cookie
    cookie_samesite: str = "lax"
    header_name: str = "X-CSRF-Token"
    form_field_name: str = "csrf_token"
    safe_methods: set[str] = field(default_factory=lambda: {"GET", "HEAD", "OPTIONS", "TRACE"})


class CSRFProtection:
    """
    CSRF protection using double-submit cookie pattern.

    Uses HMAC-SHA256 to sign tokens with a timestamp for expiration and
    optional session ID binding.
    Token format: ``{random_bytes}.{timestamp}.{signature}``

    Args:
        secret_key: Secret key for HMAC signing (non-empty; >= 16 bytes recommended)
        config: Optional CSRFConfig for customization
    """

    def __init__(
        self,
        secret_key: str | bytes,
        config: CSRFConfig | None = None,
    ):
        if isinstance(secret_key, str):
            if not secret_key or not secret_key.strip():
                raise ValueError("CSRF secret_key must not be empty")
            key_bytes = secret_key.encode("utf-8")
        elif isinstance(secret_key, bytes):
            if not secret_key:
                raise ValueError("CSRF secret_key must not be empty")
            key_bytes = secret_key
        else:
            raise TypeError("CSRF secret_key must be str or bytes")

        if len(key_bytes) < _MIN_RECOMMENDED_KEY_BYTES:
            warnings.warn(
                "CSRF secret_key is shorter than 16 bytes; "
                "use at least 32 random bytes in production.",
                UserWarning,
                stacklevel=2,
            )

        self.secret_key: bytes = key_bytes
        self.config = config or CSRFConfig()

    def _sign(
        self,
        random_b64: str,
        timestamp_str: str,
        session_id: str | None = None,
    ) -> str:
        """Compute URL-safe base64 HMAC-SHA256 signature for token components."""
        if session_id:
            message = f"{random_b64}.{timestamp_str}:sid:{session_id}"
        else:
            message = f"{random_b64}.{timestamp_str}"
        signature = hmac.new(self.secret_key, message.encode("utf-8"), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")

    @staticmethod
    def _extract_session_id(request: Any) -> str | None:
        """Extract a persisted session ID from ``request.state.session.id`` if present.

        Unpersisted anonymous sessions (``is_new=True`` without pending
        modifications/rotation) and destroyed sessions return ``None`` because
        no session cookie exists for them across requests.
        """
        state = getattr(request, "state", None)
        if state is None:
            return None
        session = getattr(state, "session", None)
        if session is None:
            return None
        if getattr(session, "is_destroyed", False):
            return None
        if (
            getattr(session, "is_new", False)
            and not getattr(session, "is_modified", False)
            and not getattr(session, "_rotated", False)
        ):
            return None
        sid = getattr(session, "id", None)
        if isinstance(sid, str) and sid:
            return sid
        return None

    def generate_token(self, session_id: str | None = None) -> str:
        """
        Generate a new CSRF token.

        Args:
            session_id: Optional session ID to cryptographically bind the token to.

        Returns:
            A signed token string in format: ``{random}.{timestamp}.{signature}``
        """
        random_bytes = secrets.token_bytes(32)
        random_b64 = base64.urlsafe_b64encode(random_bytes).decode("ascii").rstrip("=")
        timestamp_str = str(int(time.time()))
        signature_b64 = self._sign(random_b64, timestamp_str, session_id=session_id)
        return f"{random_b64}.{timestamp_str}.{signature_b64}"

    def validate_token(self, token: str, session_id: str | None = None) -> bool:
        """
        Validate a CSRF token.

        Checks:
        1. Token format is correct (3 non-empty dot-separated parts)
        2. Signature is valid (including optional session ID binding)
        3. Token is not expired and not issued in the far future

        Args:
            token: The token string to validate
            session_id: Optional session ID the token must be bound to

        Returns:
            True if token is valid, False otherwise
        """
        if not token or not isinstance(token, str):
            return False

        parts = token.split(".")
        if len(parts) != 3:
            return False

        random_b64, timestamp_str, signature_b64 = parts
        if not random_b64 or not timestamp_str or not signature_b64:
            return False

        try:
            timestamp = int(timestamp_str)
            now = time.time()
            if now - timestamp > self.config.token_expiry:
                return False
            if timestamp > now + _MAX_CLOCK_SKEW_SECONDS:
                return False

            expected_b64 = self._sign(random_b64, timestamp_str, session_id=session_id)
            return hmac.compare_digest(signature_b64, expected_b64)
        except (ValueError, TypeError):
            return False

    def set_cookie(
        self,
        response: Response,
        token: str | None = None,
        *,
        session_id: str | None = None,
    ) -> str:
        """
        Set the CSRF cookie on a response.

        Args:
            response: The response to set the cookie on
            token: Optional token to use (generates new one if not provided)
            session_id: Optional session ID to bind a newly generated token to

        Returns:
            The token that was set
        """
        if token is None:
            token = self.generate_token(session_id=session_id)

        response.set_cookie(
            key=self.config.cookie_name,
            value=token,
            max_age=self.config.token_expiry,
            path=self.config.cookie_path,
            secure=self.config.cookie_secure,
            httponly=self.config.cookie_httponly,
            samesite=self.config.cookie_samesite,
        )
        return token

    def get_token_from_request(self, request: Request) -> str | None:
        """
        Extract submitted CSRF token from request header or parsed form data.

        NEVER falls back to cookies (which would defeat double-submit protection).

        Args:
            request: The incoming request

        Returns:
            The submitted token if found, None otherwise
        """
        token = _get_header_case_insensitive(
            getattr(request, "headers", None),
            self.config.header_name,
        )
        if token:
            return token

        # Check already-parsed form data if available (never cookies!)
        cached_form = getattr(request, "_form", None)
        if isinstance(cached_form, Mapping):
            form_token = cached_form.get(self.config.form_field_name)
            if isinstance(form_token, str) and form_token:
                return form_token

        return None

    async def validate_request(
        self,
        request: Request,
        *,
        session_id: str | None = None,
    ) -> bool:
        """
        Validate CSRF token in a request.

        For safe methods (GET, HEAD, OPTIONS, TRACE), always returns True.
        For other methods, validates the submitted token (header or form field)
        against the CSRF cookie and verifies its HMAC signature and expiration.

        Args:
            request: The incoming request
            session_id: Optional explicit session ID override (defaults to
                ``request.state.session.id`` when present).

        Returns:
            True if valid, False otherwise
        """
        if request.method.upper() in self.config.safe_methods:
            return True

        submitted_token = self.get_token_from_request(request)

        if not submitted_token:
            raw_ct = _get_header_case_insensitive(
                getattr(request, "headers", None), "content-type"
            )
            content_type = (raw_ct or "").lower()
            if (
                "application/x-www-form-urlencoded" in content_type
                or "multipart/form-data" in content_type
            ) and callable(getattr(request, "form", None)):
                try:
                    form = await request.form()
                    candidate = form.get(self.config.form_field_name)
                    if isinstance(candidate, str) and candidate:
                        submitted_token = candidate
                except Exception:
                    submitted_token = None

        cookie_token = request.cookies.get(self.config.cookie_name)

        if (
            not submitted_token
            or not cookie_token
            or not isinstance(submitted_token, str)
            or not isinstance(cookie_token, str)
        ):
            return False

        if not hmac.compare_digest(submitted_token, cookie_token):
            return False

        effective_session_id = (
            session_id if session_id is not None else self._extract_session_id(request)
        )
        return self.validate_token(submitted_token, session_id=effective_session_id)


def csrf_protect(
    csrf: CSRFProtection,
    error_message: str = "CSRF validation failed",
) -> Callable[..., Any]:
    """
    Decorator factory for CSRF protection on endpoints.

    Locates the ``Request`` parameter cleanly from either positional or keyword
    arguments, supporting FastAPI routes with path/query parameters before ``request``.

    Example:
        ```python
        csrf = CSRFProtection(secret_key="your-strong-random-secret-key")

        @app.post("/items/{item_id}")
        @csrf_protect(csrf)
        async def submit(item_id: int, request: Request):
            # This endpoint is protected
            pass
        ```

    Args:
        csrf: CSRFProtection instance
        error_message: Custom error message for validation failure

    Returns:
        Decorator function
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            request = _extract_request(args, kwargs)
            if request is None or not await csrf.validate_request(request):
                raise HTTPException(
                    status_code=403,
                    detail=error_message,
                )
            return await func(*args, **kwargs)

        return wrapper

    return decorator

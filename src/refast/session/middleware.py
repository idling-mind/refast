"""Pure ASGI session middleware for HTTP and WebSocket session handling."""

import base64
import hashlib
import hmac
import logging
import re
import secrets
from http.cookies import SimpleCookie

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import HTTPConnection, cookie_parser
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from refast.session.session import Session, SessionData
from refast.session.stores.base import SessionStore
from refast.session.stores.memory import MemorySessionStore

logger = logging.getLogger(__name__)

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
_MAX_COOKIE_VALUE_LENGTH = 256


class SessionMiddleware:
    """
    Pure ASGI middleware that handles session lifecycle for HTTP and WebSocket connections.

    - Extracts and verifies HMAC-SHA256 signed session cookies
    - Loads session from store (or creates a fresh lazy session)
    - Attaches session to ``scope["state"]["session"]`` (accessible via
      ``request.state.session`` and ``websocket.state.session``)
    - Persists modified/rotated sessions (including on exceptions) and emits ``Set-Cookie``
    - Deletes the session cookie without resurrecting data when ``session.destroy()`` is called
    - Touches sliding TTL on read-only existing sessions without emitting unnecessary ``Set-Cookie``
    - Avoids emitting phantom cookies for unmodified anonymous sessions

    Example:
        ```python
        app = FastAPI()

        store = MemorySessionStore()
        app.add_middleware(
            SessionMiddleware,
            store=store,
            cookie_name="refast_session",
            secret_key="your-secret-key",
        )

        @app.get("/")
        async def home(request: Request):
            session = request.state.session
            session.set("visits", session.get("visits", 0) + 1)
            return {"visits": session.get("visits")}
        ```
    """

    def __init__(
        self,
        app: ASGIApp,
        store: SessionStore | None = None,
        cookie_name: str = "refast_session",
        cookie_max_age: int = 3600,
        cookie_path: str = "/",
        cookie_domain: str | None = None,
        cookie_secure: bool | None = None,
        cookie_httponly: bool = True,
        cookie_samesite: str = "lax",
        secret_key: str | None = None,
    ):
        """
        Initialize the session middleware.

        Args:
            app: The ASGI application
            store: Session store backend (defaults to MemorySessionStore)
            cookie_name: Name of the session cookie
            cookie_max_age: Cookie max age in seconds
            cookie_path: Cookie path
            cookie_domain: Cookie domain
            cookie_secure: Whether cookie requires HTTPS (None = auto-detect from scheme)
            cookie_httponly: Whether cookie is HTTP-only
            cookie_samesite: Cookie SameSite policy
            secret_key: Secret key for HMAC-SHA256 cookie signing
        """
        self.app = app
        self.store = store or MemorySessionStore()
        self.cookie_name = cookie_name
        self.cookie_max_age = cookie_max_age
        self.cookie_path = cookie_path
        self.cookie_domain = cookie_domain
        self.cookie_secure = cookie_secure
        self.cookie_httponly = cookie_httponly
        self.cookie_samesite = cookie_samesite

        if secret_key:
            self.secret_key = secret_key
        else:
            self.secret_key = secrets.token_urlsafe(32)
            logger.warning(
                "SessionMiddleware initialized without a secret_key; generated an ephemeral "
                "per-process secret key. Sessions will not survive restarts or work across "
                "multiple workers. Provide an explicit secret_key in production."
            )
        self._secret_bytes = self.secret_key.encode("utf-8")

    def _sign_session_id(self, session_id: str) -> str:
        """Sign a session ID with HMAC-SHA256 producing ``<session_id>.<sig>``."""
        digest = hmac.new(
            self._secret_bytes,
            session_id.encode("utf-8"),
            hashlib.sha256,
        ).digest()
        sig = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        return f"{session_id}.{sig}"

    def _verify_cookie_value(self, raw_value: str | None) -> str | None:
        """Verify an HMAC-SHA256 signed cookie value and return the session ID or None."""
        if not raw_value or not isinstance(raw_value, str):
            return None
        if len(raw_value) > _MAX_COOKIE_VALUE_LENGTH or "." not in raw_value:
            return None

        session_id, sig = raw_value.rsplit(".", 1)
        if not _SESSION_ID_RE.fullmatch(session_id):
            return None

        expected_digest = hmac.new(
            self._secret_bytes,
            session_id.encode("utf-8"),
            hashlib.sha256,
        ).digest()
        expected_sig = base64.urlsafe_b64encode(expected_digest).rstrip(b"=").decode("ascii")
        if not hmac.compare_digest(sig, expected_sig):
            return None

        return session_id

    def _extract_cookie_from_scope(self, scope: Scope) -> str | None:
        """Extract the raw session cookie value from ASGI scope headers."""
        headers = Headers(scope=scope)
        cookie_headers = headers.getlist("cookie")
        if not cookie_headers:
            return None
        parsed = cookie_parser("; ".join(cookie_headers))
        return parsed.get(self.cookie_name)

    def _is_secure_cookie(self, scope: Scope) -> bool:
        """Determine whether the Secure cookie attribute should be set."""
        if self.cookie_secure is not None:
            return self.cookie_secure
        return scope.get("scheme") in ("https", "wss")

    def _format_set_cookie(
        self,
        value: str,
        *,
        max_age: int | None,
        secure: bool,
        expires: str | None = None,
    ) -> str:
        """Build an RFC-compliant Set-Cookie header value."""
        cookie: SimpleCookie[str] = SimpleCookie()
        cookie[self.cookie_name] = value
        morsel = cookie[self.cookie_name]
        if max_age is not None:
            morsel["max-age"] = str(max_age)
        if expires is not None:
            morsel["expires"] = expires
        if self.cookie_path:
            morsel["path"] = self.cookie_path
        if self.cookie_domain:
            morsel["domain"] = self.cookie_domain
        if secure:
            morsel["secure"] = True
        if self.cookie_httponly:
            morsel["httponly"] = True
        if self.cookie_samesite:
            morsel["samesite"] = self.cookie_samesite
        return cookie.output(header="").strip()

    async def _load_session(self, session_id: str | None) -> tuple[Session, bool]:
        """
        Load an existing session from the store or create a new one.

        Args:
            session_id: Verified session ID from cookie, or None

        Returns:
            Tuple of ``(session, loaded_from_store)``
        """
        if session_id:
            data = await self.store.get(session_id)
            if data is not None:
                try:
                    session_data = SessionData.from_dict(data)
                except ValueError as exc:
                    logger.warning(
                        "Corrupted session data in store for session %r: %s",
                        session_id,
                        exc,
                    )
                else:
                    if not session_data.is_expired():
                        return Session(session_data, self.store, is_new=False), True
                    await self.store.delete(session_id)

        return Session(SessionData(), self.store, is_new=True), False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Process HTTP and WebSocket ASGI scopes with session lifecycle handling."""
        scope_type = scope.get("type")
        if scope_type not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        raw_cookie = self._extract_cookie_from_scope(scope)
        verified_session_id = self._verify_cookie_value(raw_cookie)
        session, loaded_from_store = await self._load_session(verified_session_id)

        state = scope.setdefault("state", {})
        state["session"] = session

        if scope_type == "websocket":
            try:
                await self.app(scope, receive, send)
            finally:
                if session.is_destroyed:
                    pass
                elif session.is_modified or session._rotated:
                    await session.save(ttl=self.cookie_max_age)
                elif loaded_from_store:
                    await self.store.touch(session.id, self.cookie_max_age)
            return

        # HTTP scope
        secure = self._is_secure_cookie(scope)

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                if session.is_destroyed:
                    headers = MutableHeaders(scope=message)
                    headers.append(
                        "set-cookie",
                        self._format_set_cookie(
                            "",
                            max_age=0,
                            secure=secure,
                            expires="Thu, 01 Jan 1970 00:00:00 GMT",
                        ),
                    )
                elif session.is_modified or session._rotated:
                    await session.save(ttl=self.cookie_max_age)
                    cookie_max_age = session._compute_effective_ttl(self.cookie_max_age)
                    if cookie_max_age is None:
                        cookie_max_age = self.cookie_max_age
                    signed_value = self._sign_session_id(session.id)
                    headers = MutableHeaders(scope=message)
                    headers.append(
                        "set-cookie",
                        self._format_set_cookie(
                            signed_value,
                            max_age=cookie_max_age,
                            secure=secure,
                        ),
                    )
                elif loaded_from_store:
                    await self.store.touch(session.id, self.cookie_max_age)

            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            if not session.is_destroyed and (session.is_modified or session._rotated):
                await session.save(ttl=self.cookie_max_age)


def get_session(request: HTTPConnection) -> Session:
    """
    Dependency to get session from an HTTP request or WebSocket connection.

    Example:
        ```python
        from fastapi import Depends

        @app.get("/")
        async def home(session: Session = Depends(get_session)):
            return {"user": session.get("user")}
        ```

    Args:
        request: The FastAPI Request or WebSocket connection

    Returns:
        The session from connection state
    """
    return request.state.session

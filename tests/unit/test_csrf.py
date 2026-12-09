"""Tests for CSRF protection module."""

from __future__ import annotations

import time
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from starlette.responses import Response

from refast.security.csrf import CSRFConfig, CSRFProtection, csrf_protect


class TestCSRFConfig:
    """Tests for CSRFConfig dataclass."""

    def test_default_values(self) -> None:
        """Test default configuration values."""
        config = CSRFConfig()

        assert config.token_expiry == 3600
        assert config.cookie_name == "csrf_token"
        assert config.cookie_secure is True
        assert config.cookie_httponly is False
        assert config.cookie_samesite == "lax"
        assert config.header_name == "X-CSRF-Token"
        assert config.safe_methods == {"GET", "HEAD", "OPTIONS", "TRACE"}

    def test_custom_values(self) -> None:
        """Test custom configuration values."""
        config = CSRFConfig(
            token_expiry=7200,
            cookie_name="my_csrf",
            cookie_secure=False,
            header_name="X-My-CSRF",
        )

        assert config.token_expiry == 7200
        assert config.cookie_name == "my_csrf"
        assert config.cookie_secure is False
        assert config.header_name == "X-My-CSRF"


class TestCSRFProtection:
    """Tests for CSRFProtection class."""

    @pytest.fixture
    def csrf(self) -> CSRFProtection:
        """Create a CSRFProtection instance for testing."""
        return CSRFProtection(secret_key="test-secret-key-12345")

    @pytest.fixture
    def csrf_short_expiry(self) -> CSRFProtection:
        """Create a CSRFProtection with short expiry for testing."""
        config = CSRFConfig(token_expiry=1)  # 1 second
        return CSRFProtection(secret_key="test-secret-key", config=config)

    def test_init_with_string_key(self) -> None:
        """Test initialization with string secret key."""
        csrf = CSRFProtection(secret_key="my-secret")
        assert csrf.secret_key == b"my-secret"

    def test_init_with_bytes_key(self) -> None:
        """Test initialization with bytes secret key."""
        csrf = CSRFProtection(secret_key=b"my-secret")
        assert csrf.secret_key == b"my-secret"

    def test_init_with_custom_config(self) -> None:
        """Test initialization with custom config."""
        config = CSRFConfig(token_expiry=7200)
        csrf = CSRFProtection(secret_key="test", config=config)
        assert csrf.config.token_expiry == 7200

    def test_generate_token(self, csrf: CSRFProtection) -> None:
        """Test token generation."""
        token = csrf.generate_token()

        assert token is not None
        assert isinstance(token, str)
        # Token format: {random}.{timestamp}.{signature}
        parts = token.split(".")
        assert len(parts) == 3

    def test_tokens_are_unique(self, csrf: CSRFProtection) -> None:
        """Test that generated tokens are unique."""
        token1 = csrf.generate_token()
        token2 = csrf.generate_token()

        assert token1 != token2

    def test_validate_valid_token(self, csrf: CSRFProtection) -> None:
        """Test validation of a valid token."""
        token = csrf.generate_token()
        assert csrf.validate_token(token) is True

    def test_validate_invalid_token(self, csrf: CSRFProtection) -> None:
        """Test validation of invalid tokens."""
        assert csrf.validate_token("") is False
        assert csrf.validate_token("invalid") is False
        assert csrf.validate_token("a.b.c") is False
        assert csrf.validate_token("not-a-real-token") is False

    def test_validate_tampered_token(self, csrf: CSRFProtection) -> None:
        """Test validation of tampered tokens."""
        token = csrf.generate_token()
        parts = token.split(".")

        # Tamper with random part
        tampered_random = "tampered" + "." + parts[1] + "." + parts[2]
        assert csrf.validate_token(tampered_random) is False

        # Tamper with timestamp
        tampered_timestamp = parts[0] + "." + "9999999999" + "." + parts[2]
        assert csrf.validate_token(tampered_timestamp) is False

        # Tamper with signature
        tampered_signature = parts[0] + "." + parts[1] + "." + "tampered"
        assert csrf.validate_token(tampered_signature) is False

    def test_validate_expired_token(self, csrf_short_expiry: CSRFProtection) -> None:
        """Test validation of expired tokens."""
        token = csrf_short_expiry.generate_token()

        # Token should be valid immediately
        assert csrf_short_expiry.validate_token(token) is True

        # Wait for expiration
        time.sleep(1.5)

        # Token should be expired
        assert csrf_short_expiry.validate_token(token) is False

    def test_validate_wrong_secret(self) -> None:
        """Test that tokens fail validation with wrong secret."""
        csrf1 = CSRFProtection(secret_key="secret-1")
        csrf2 = CSRFProtection(secret_key="secret-2")

        token = csrf1.generate_token()
        assert csrf1.validate_token(token) is True
        assert csrf2.validate_token(token) is False

    def test_set_cookie(self, csrf: CSRFProtection) -> None:
        """Test setting CSRF cookie on response."""
        response = Response()

        token = csrf.set_cookie(response)

        assert token is not None
        assert "csrf_token" in response.headers.get("set-cookie", "")

    def test_set_cookie_with_custom_token(self, csrf: CSRFProtection) -> None:
        """Test setting cookie with provided token."""
        response = Response()
        custom_token = csrf.generate_token()

        returned_token = csrf.set_cookie(response, token=custom_token)

        assert returned_token == custom_token

    def test_get_token_from_request_header(self, csrf: CSRFProtection) -> None:
        """Test extracting token from request header."""
        request = MagicMock()
        request.headers = {"X-CSRF-Token": "header-token"}
        request.cookies = {}

        token = csrf.get_token_from_request(request)
        assert token == "header-token"

    def test_get_token_from_request_never_reads_cookie(self, csrf: CSRFProtection) -> None:
        """Test get_token_from_request does NOT fall back to cookies (prevents self-bypass)."""
        request = MagicMock()
        request.headers = {}
        request.cookies = {"csrf_token": "cookie-token"}
        request._form = None

        token = csrf.get_token_from_request(request)
        assert token is None

    def test_get_token_header_priority(self, csrf: CSRFProtection) -> None:
        """Test that header takes priority over cookie."""
        request = MagicMock()
        request.headers = {"X-CSRF-Token": "header-token"}
        request.cookies = {"csrf_token": "cookie-token"}

        token = csrf.get_token_from_request(request)
        assert token == "header-token"

    @pytest.mark.asyncio
    async def test_validate_request_safe_methods(self, csrf: CSRFProtection) -> None:
        """Test that safe methods pass validation."""
        for method in ["GET", "HEAD", "OPTIONS", "TRACE"]:
            request = MagicMock()
            request.method = method

            result = await csrf.validate_request(request)
            assert result is True

    @pytest.mark.asyncio
    async def test_validate_request_post_without_token(self, csrf: CSRFProtection) -> None:
        """Test POST request fails without token."""
        request = MagicMock()
        request.method = "POST"
        request.headers = {}
        request.cookies = {}

        result = await csrf.validate_request(request)
        assert result is False

    @pytest.mark.asyncio
    async def test_validate_request_post_with_matching_tokens(self, csrf: CSRFProtection) -> None:
        """Test POST request succeeds with matching tokens."""
        token = csrf.generate_token()

        request = MagicMock()
        request.method = "POST"
        request.headers = {"X-CSRF-Token": token}
        request.cookies = {"csrf_token": token}

        result = await csrf.validate_request(request)
        assert result is True

    @pytest.mark.asyncio
    async def test_validate_request_post_with_mismatched_tokens(self, csrf: CSRFProtection) -> None:
        """Test POST request fails with mismatched tokens."""
        token1 = csrf.generate_token()
        token2 = csrf.generate_token()

        request = MagicMock()
        request.method = "POST"
        request.headers = {"X-CSRF-Token": token1}
        request.cookies = {"csrf_token": token2}

        result = await csrf.validate_request(request)
        assert result is False


class TestCSRFProtectDecorator:
    """Tests for csrf_protect decorator."""

    @pytest.fixture
    def csrf(self) -> CSRFProtection:
        """Create a CSRFProtection instance."""
        return CSRFProtection(secret_key="test-secret")

    @pytest.mark.asyncio
    async def test_decorator_passes_valid_request(self, csrf: CSRFProtection) -> None:
        """Test decorator allows valid CSRF request."""
        token = csrf.generate_token()

        request = MagicMock()
        request.method = "POST"
        request.headers = {"X-CSRF-Token": token}
        request.cookies = {"csrf_token": token}

        @csrf_protect(csrf)
        async def handler(request: MagicMock) -> dict[str, str]:
            return {"status": "ok"}

        result = await handler(request)
        assert result == {"status": "ok"}

    @pytest.mark.asyncio
    async def test_decorator_blocks_invalid_request(self, csrf: CSRFProtection) -> None:
        """Test decorator blocks invalid CSRF request."""
        from fastapi import HTTPException

        request = MagicMock()
        request.method = "POST"
        request.headers = {}
        request.cookies = {}

        @csrf_protect(csrf)
        async def handler(request: MagicMock) -> dict[str, str]:
            return {"status": "ok"}

        with pytest.raises(HTTPException) as exc_info:
            await handler(request)

        assert exc_info.value.status_code == 403
        assert "CSRF" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_decorator_custom_error_message(self, csrf: CSRFProtection) -> None:
        """Test decorator with custom error message."""
        from fastapi import HTTPException

        request = MagicMock()
        request.method = "POST"
        request.headers = {}
        request.cookies = {}

        @csrf_protect(csrf, error_message="Custom CSRF error")
        async def handler(request: MagicMock) -> dict[str, str]:
            return {"status": "ok"}

        with pytest.raises(HTTPException) as exc_info:
            await handler(request)

        assert exc_info.value.detail == "Custom CSRF error"


class TestCSRFHardening:
    """Tests for CSRF hardening: key validation, session binding, path=/, decorator ordering."""

    def test_rejects_empty_secret_key(self) -> None:
        """Test empty or whitespace-only secret keys are rejected."""
        with pytest.raises(ValueError, match="must not be empty"):
            CSRFProtection(secret_key="")
        with pytest.raises(ValueError, match="must not be empty"):
            CSRFProtection(secret_key="   ")
        with pytest.raises(ValueError, match="must not be empty"):
            CSRFProtection(secret_key=b"")

    def test_warns_on_short_secret_key(self) -> None:
        """Test short secret keys emit a UserWarning while strong keys do not."""
        with pytest.warns(UserWarning, match="shorter than 16 bytes"):
            CSRFProtection(secret_key="short-key")

    def test_no_shared_current_token_attribute(self) -> None:
        """Test CSRFProtection does not store shared mutable _current_token state."""
        csrf = CSRFProtection(secret_key="a-strong-secret-key-32-bytes-long!")
        csrf.generate_token()
        assert not hasattr(csrf, "_current_token")

    def test_set_cookie_includes_root_path(self) -> None:
        """Test set_cookie explicitly sets Path=/."""
        csrf = CSRFProtection(secret_key="a-strong-secret-key-32-bytes-long!")
        response = Response()
        csrf.set_cookie(response)
        cookie_header = response.headers.get("set-cookie", "")
        assert "Path=/" in cookie_header

    def test_session_id_binding(self) -> None:
        """Test tokens bound to a session ID only validate for that session."""
        csrf = CSRFProtection(secret_key="a-strong-secret-key-32-bytes-long!")
        token_a = csrf.generate_token(session_id="session-a")
        token_unbound = csrf.generate_token()

        assert csrf.validate_token(token_a, session_id="session-a") is True
        assert csrf.validate_token(token_a, session_id="session-b") is False
        assert csrf.validate_token(token_a, session_id=None) is False
        assert csrf.validate_token(token_unbound, session_id="session-a") is False
        assert csrf.validate_token(token_unbound) is True

    @pytest.mark.asyncio
    async def test_validate_request_uses_request_state_session_id(self) -> None:
        """Test validate_request automatically binds to request.state.session.id."""
        from types import SimpleNamespace

        csrf = CSRFProtection(secret_key="a-strong-secret-key-32-bytes-long!")
        token_for_a = csrf.generate_token(session_id="sess-A")

        req_a = MagicMock()
        req_a.method = "POST"
        req_a.headers = {"X-CSRF-Token": token_for_a}
        req_a.cookies = {"csrf_token": token_for_a}
        req_a.state = SimpleNamespace(session=SimpleNamespace(id="sess-A"))

        req_b = MagicMock()
        req_b.method = "POST"
        req_b.headers = {"X-CSRF-Token": token_for_a}
        req_b.cookies = {"csrf_token": token_for_a}
        req_b.state = SimpleNamespace(session=SimpleNamespace(id="sess-B"))

        assert await csrf.validate_request(req_a) is True
        assert await csrf.validate_request(req_b) is False

    def test_csrf_protect_decorator_with_fastapi_path_params_before_request(self) -> None:
        """Test @csrf_protect works when FastAPI path/query params appear before request."""
        csrf = CSRFProtection(
            secret_key="a-strong-secret-key-32-bytes-long!",
            config=CSRFConfig(cookie_secure=False),
        )
        app = FastAPI()

        @app.post("/items/{item_id}")
        @csrf_protect(csrf)
        async def update_item(item_id: int, request: Request, label: str = "default") -> dict:
            return {"item_id": item_id, "label": label, "method": request.method}

        client = TestClient(app)

        # Missing token -> 403
        resp_fail = client.post("/items/42?label=test")
        assert resp_fail.status_code == 403

        # Valid token -> 200 and params preserved
        token = csrf.generate_token()
        client.cookies.set("csrf_token", token)
        resp_ok = client.post("/items/42?label=test", headers={"X-CSRF-Token": token})
        assert resp_ok.status_code == 200
        assert resp_ok.json() == {"item_id": 42, "label": "test", "method": "POST"}

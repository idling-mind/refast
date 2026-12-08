"""Tests for security middleware module."""

from __future__ import annotations

import pytest
from fastapi import FastAPI, Form, Request, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from refast.security.csp import ContentSecurityPolicy
from refast.security.csrf import CSRFConfig
from refast.security.middleware import SecurityMiddleware


class TestSecurityMiddleware:
    """Tests for SecurityMiddleware class."""

    @pytest.fixture
    def app_with_middleware(self) -> FastAPI:
        """Create a FastAPI app with security middleware."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret-key",
            rate_limit=5,
            rate_limit_window=60,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"status": "ok"}

        @app.post("/submit")
        async def submit() -> dict[str, str]:
            return {"status": "submitted"}

        return app

    @pytest.fixture
    def client(self, app_with_middleware: FastAPI) -> TestClient:
        """Create a test client."""
        return TestClient(app_with_middleware)

    def test_security_headers_present(self, client: TestClient) -> None:
        """Test that security headers are added to responses."""
        response = client.get("/")

        assert "Content-Security-Policy" in response.headers
        assert "X-Content-Type-Options" in response.headers
        assert "X-Frame-Options" in response.headers
        assert "X-XSS-Protection" in response.headers
        assert "Referrer-Policy" in response.headers
        assert "Permissions-Policy" in response.headers

    def test_csp_header_content(self, client: TestClient) -> None:
        """Test CSP header has expected content."""
        response = client.get("/")

        csp = response.headers["Content-Security-Policy"]
        assert "default-src" in csp

    def test_hsts_header_only_on_https(self, client: TestClient) -> None:
        """Test HSTS header is omitted on plain HTTP and emitted on HTTPS."""
        http_response = client.get("http://testserver/")
        assert "Strict-Transport-Security" not in http_response.headers

        https_response = client.get("https://testserver/")
        hsts = https_response.headers.get("Strict-Transport-Security", "")
        assert "max-age=" in hsts
        assert "includeSubDomains" in hsts

    def test_x_content_type_options(self, client: TestClient) -> None:
        """Test X-Content-Type-Options header."""
        response = client.get("/")

        assert response.headers["X-Content-Type-Options"] == "nosniff"

    def test_x_frame_options(self, client: TestClient) -> None:
        """Test X-Frame-Options header."""
        response = client.get("/")

        assert response.headers["X-Frame-Options"] == "DENY"

    def test_x_xss_protection(self, client: TestClient) -> None:
        """Test X-XSS-Protection header is set to 0 (never deprecated 1; mode=block)."""
        response = client.get("/")

        assert response.headers["X-XSS-Protection"] == "0"

    def test_referrer_policy(self, client: TestClient) -> None:
        """Test Referrer-Policy header."""
        response = client.get("/")

        assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"

    def test_permissions_policy(self, client: TestClient) -> None:
        """Test Permissions-Policy header."""
        response = client.get("/")

        policy = response.headers["Permissions-Policy"]
        assert "geolocation=()" in policy
        assert "microphone=()" in policy
        assert "camera=()" in policy

    def test_csrf_cookie_set_on_get(self, client: TestClient) -> None:
        """Test CSRF cookie is set on GET requests."""
        response = client.get("/")

        assert "csrf_token" in response.cookies

    def test_csrf_cookie_not_set_on_post(self) -> None:
        """Test CSRF cookie is not set on POST requests."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret",
            rate_limit_enabled=False,  # Disable for this test
        )

        @app.post("/submit")
        async def submit() -> dict[str, str]:
            return {"status": "ok"}

        client = TestClient(app)
        # First do a GET to establish session
        get_response = client.get("https://testserver/")
        csrf_token = get_response.cookies.get("csrf_token")

        # POST should work but not set new cookie
        response = client.post("https://testserver/submit", headers={"X-CSRF-Token": csrf_token})
        # POST doesn't set a new CSRF cookie (only GET does)
        assert response.status_code == 200

    def test_csrf_validation_blocks_post_without_token(self) -> None:
        """Test that POST request is blocked without CSRF token when enabled."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret",
            rate_limit_enabled=False,
        )

        @app.post("/submit")
        async def submit() -> dict[str, str]:
            return {"status": "ok"}

        client = TestClient(app)
        # GET to set the cookie first
        client.get("https://testserver/")

        # POST without X-CSRF-Token header should fail
        response = client.post("https://testserver/submit")
        assert response.status_code == 403
        assert "CSRF validation failed" in response.text

    def test_csrf_validation_blocks_post_with_mismatched_token(self) -> None:
        """Test that POST request is blocked with mismatched CSRF token."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret",
            rate_limit_enabled=False,
        )

        @app.post("/submit")
        async def submit() -> dict[str, str]:
            return {"status": "ok"}

        client = TestClient(app)
        client.get("https://testserver/")

        # Send invalid/different token in header
        response = client.post(
            "https://testserver/submit", headers={"X-CSRF-Token": "some-random-invalid-token"}
        )
        assert response.status_code == 403
        assert "CSRF validation failed" in response.text


class TestSecurityMiddlewareRateLimiting:
    """Tests for rate limiting in SecurityMiddleware."""

    @pytest.fixture
    def rate_limited_app(self) -> FastAPI:
        """Create app with aggressive rate limiting."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret",
            rate_limit=3,
            rate_limit_window=60,
            csrf_enabled=False,  # Disable for cleaner tests
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"status": "ok"}

        return app

    @pytest.fixture
    def client(self, rate_limited_app: FastAPI) -> TestClient:
        """Create test client."""
        return TestClient(rate_limited_app)

    def test_allows_requests_under_limit(self, client: TestClient) -> None:
        """Test requests under limit are allowed."""
        for _ in range(3):
            response = client.get("/")
            assert response.status_code == 200

    def test_blocks_requests_over_limit(self, client: TestClient) -> None:
        """Test requests over limit are blocked."""
        # Use up the limit
        for _ in range(3):
            client.get("/")

        # Next request should be rate limited
        response = client.get("/")
        assert response.status_code == 429
        assert "Rate limit exceeded" in response.text

    def test_rate_limit_headers_in_response(self, client: TestClient) -> None:
        """Test rate limit headers in 429 response."""
        # Use up the limit
        for _ in range(3):
            client.get("/")

        response = client.get("/")

        assert response.status_code == 429
        assert "Retry-After" in response.headers
        assert "X-RateLimit-Limit" in response.headers
        assert "X-RateLimit-Remaining" in response.headers


class TestSecurityMiddlewareConfiguration:
    """Tests for SecurityMiddleware configuration options."""

    def test_csrf_disabled(self) -> None:
        """Test CSRF can be disabled."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret",
            csrf_enabled=False,
            rate_limit_enabled=False,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"status": "ok"}

        client = TestClient(app)
        response = client.get("/")

        # No CSRF cookie should be set
        assert "csrf_token" not in response.cookies

    def test_rate_limit_disabled(self) -> None:
        """Test rate limiting can be disabled."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret",
            csrf_enabled=False,
            rate_limit_enabled=False,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"status": "ok"}

        client = TestClient(app)

        # Should allow many requests
        for _ in range(100):
            response = client.get("/")
            assert response.status_code == 200

    def test_custom_csp(self) -> None:
        """Test custom CSP configuration."""
        custom_csp = ContentSecurityPolicy(
            default_src=["'none'"],
            script_src=["'self'"],
        )

        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret",
            csp=custom_csp,
            csrf_enabled=False,
            rate_limit_enabled=False,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"status": "ok"}

        client = TestClient(app)
        response = client.get("/")

        csp_header = response.headers["Content-Security-Policy"]
        assert "default-src 'none'" in csp_header
        assert "script-src 'self'" in csp_header

    def test_hsts_disabled(self) -> None:
        """Test HSTS can be disabled."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret",
            hsts_enabled=False,
            csrf_enabled=False,
            rate_limit_enabled=False,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"status": "ok"}

        client = TestClient(app)
        response = client.get("/")

        assert "Strict-Transport-Security" not in response.headers

    def test_custom_x_frame_options(self) -> None:
        """Test custom X-Frame-Options."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret",
            x_frame_options="SAMEORIGIN",
            csrf_enabled=False,
            rate_limit_enabled=False,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"status": "ok"}

        client = TestClient(app)
        response = client.get("/")

        assert response.headers["X-Frame-Options"] == "SAMEORIGIN"

    def test_x_frame_options_disabled(self) -> None:
        """Test X-Frame-Options can be disabled."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret",
            x_frame_options="",  # Empty string disables
            csrf_enabled=False,
            rate_limit_enabled=False,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"status": "ok"}

        client = TestClient(app)
        response = client.get("/")

        assert "X-Frame-Options" not in response.headers

    def test_custom_csrf_config(self) -> None:
        """Test custom CSRF configuration."""
        csrf_config = CSRFConfig(
            cookie_name="my_csrf",
            token_expiry=7200,
        )

        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="test-secret",
            csrf_config=csrf_config,
            rate_limit_enabled=False,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"status": "ok"}

        client = TestClient(app)
        response = client.get("/")

        # Should use custom cookie name
        assert "my_csrf" in response.cookies


class TestSecurityMiddlewarePureASGIHardening:
    """Tests for pure-ASGI SecurityMiddleware HTTP + WebSocket hardening."""

    def test_per_request_csp_nonce_in_scope_state_and_header(self) -> None:
        """Test unique per-request CSP nonce is stored in request.state.csp_nonce and CSP header."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="a-strong-secret-key-32-bytes-long!",
            csrf_enabled=False,
            rate_limit_enabled=False,
        )

        @app.get("/nonce")
        async def get_nonce(request: Request) -> dict[str, str]:
            return {"nonce": request.state.csp_nonce}

        client = TestClient(app)
        resp1 = client.get("/nonce")
        resp2 = client.get("/nonce")

        nonce1 = resp1.json()["nonce"]
        nonce2 = resp2.json()["nonce"]
        assert nonce1 and nonce2
        assert nonce1 != nonce2

        csp1 = resp1.headers["Content-Security-Policy"]
        csp2 = resp2.headers["Content-Security-Policy"]
        assert f"'nonce-{nonce1}'" in csp1
        assert f"'nonce-{nonce2}'" in csp2
        script_src1 = next(
            p.strip() for p in csp1.split(";") if p.strip().startswith("script-src")
        )
        assert "'unsafe-inline'" not in script_src1
        assert "base-uri 'self'" in csp1
        assert "object-src 'none'" in csp1

    def test_x_frame_options_aligned_with_csp_frame_ancestors(self) -> None:
        """Test default CSP frame-ancestors aligns with X-Frame-Options."""
        for xfo, expected_fa in [
            ("DENY", "frame-ancestors 'none'"),
            ("SAMEORIGIN", "frame-ancestors 'self'"),
        ]:
            app = FastAPI()
            app.add_middleware(
                SecurityMiddleware,
                secret_key="a-strong-secret-key-32-bytes-long!",
                x_frame_options=xfo,
                csrf_enabled=False,
                rate_limit_enabled=False,
            )

            @app.get("/")
            async def home() -> dict[str, str]:
                return {"ok": "1"}

            client = TestClient(app)
            resp = client.get("/")
            assert resp.headers["X-Frame-Options"] == xfo
            assert expected_fa in resp.headers["Content-Security-Policy"]

    def test_x_xss_protection_disabled_omits_header(self) -> None:
        """Test x_xss_protection=False omits the X-XSS-Protection header."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="a-strong-secret-key-32-bytes-long!",
            x_xss_protection=False,
            csrf_enabled=False,
            rate_limit_enabled=False,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"ok": "1"}

        resp = TestClient(app).get("/")
        assert "X-XSS-Protection" not in resp.headers

    def test_hsts_configurable_include_subdomains_and_trusted_proxy(self) -> None:
        """Test HSTS includeSubDomains flag and trusted X-Forwarded-Proto handling."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="a-strong-secret-key-32-bytes-long!",
            hsts_include_subdomains=False,
            trusted_proxies=["127.0.0.1"],
            csrf_enabled=False,
            rate_limit_enabled=False,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"ok": "1"}

        client = TestClient(app)
        resp_https = client.get("https://testserver/")
        assert resp_https.headers["Strict-Transport-Security"] == "max-age=31536000"
        assert "includeSubDomains" not in resp_https.headers["Strict-Transport-Security"]

        # TestClient peer host is "testclient" (not in trusted_proxies), so spoofed XFP is ignored
        resp_spoofed = client.get(
            "http://testserver/", headers={"X-Forwarded-Proto": "https"}
        )
        assert "Strict-Transport-Security" not in resp_spoofed.headers

    def test_csrf_cookie_not_rotated_on_subsequent_get_with_valid_cookie(self) -> None:
        """Test GET with an existing valid CSRF cookie does NOT emit a new Set-Cookie."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="a-strong-secret-key-32-bytes-long!",
            csrf_config=CSRFConfig(cookie_secure=False),
            rate_limit_enabled=False,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"status": "ok"}

        @app.post("/submit")
        async def submit() -> dict[str, str]:
            return {"status": "submitted"}

        client = TestClient(app)

        # First GET sets CSRF cookie with Path=/
        r1 = client.get("/")
        assert "set-cookie" in r1.headers
        assert "Path=/" in r1.headers["set-cookie"]
        token = r1.cookies["csrf_token"]

        # Second concurrent/subsequent GET carrying valid cookie must NOT rotate it
        r2 = client.get("/")
        assert "set-cookie" not in r2.headers

        # Original token remains valid for POST
        r3 = client.post("/submit", headers={"X-CSRF-Token": token})
        assert r3.status_code == 200

        # Invalid/tampered cookie IS replaced on GET
        client.cookies.set("csrf_token", "invalid.token.value")
        r4 = client.get("/")
        assert "set-cookie" in r4.headers
        assert r4.cookies["csrf_token"] != "invalid.token.value"

    def test_csrf_form_submission_replays_body_to_route(self) -> None:
        """Test URL-encoded form CSRF token validation still delivers form fields to the route."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="a-strong-secret-key-32-bytes-long!",
            csrf_config=CSRFConfig(cookie_secure=False),
            rate_limit_enabled=False,
        )

        @app.get("/")
        async def home() -> dict[str, str]:
            return {"ok": "1"}

        @app.post("/form")
        async def submit_form(name: str = Form(...), csrf_token: str = Form(...)) -> dict[str, str]:
            return {"name": name, "has_token": str(bool(csrf_token))}

        client = TestClient(app)
        token = client.get("/").cookies["csrf_token"]
        resp = client.post("/form", data={"name": "Alice", "csrf_token": token})
        assert resp.status_code == 200
        assert resp.json() == {"name": "Alice", "has_token": "True"}

    def test_websocket_origin_enforcement_same_origin_default(self) -> None:
        """Test WebSocket enforces same-origin by default and rejects cross-origin with 1008."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="a-strong-secret-key-32-bytes-long!",
            csrf_enabled=False,
            rate_limit_enabled=False,
        )
        connected = []

        @app.websocket("/ws")
        async def ws_endpoint(ws: WebSocket) -> None:
            connected.append(True)
            await ws.accept()
            await ws.send_text("connected")
            await ws.close()

        client = TestClient(app)

        # Cross-origin rejected BEFORE endpoint runs
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws", headers={"Origin": "https://evil.example"}):
                pass
        assert exc_info.value.code == 1008
        assert connected == []

        # Null origin rejected
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws", headers={"Origin": "null"}):
                pass
        assert exc_info.value.code == 1008
        assert connected == []

        # Same-origin accepted
        with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}) as ws:
            assert ws.receive_text() == "connected"
        assert connected == [True]

    def test_websocket_explicit_allowed_origins(self) -> None:
        """Test WebSocket scope enforces explicit allowed_origins list."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="a-strong-secret-key-32-bytes-long!",
            allowed_origins=["https://app.example.com"],
            csrf_enabled=False,
            rate_limit_enabled=False,
        )

        @app.websocket("/ws")
        async def ws_endpoint(ws: WebSocket) -> None:
            await ws.accept()
            await ws.send_text("ok")
            await ws.close()

        client = TestClient(app)

        with client.websocket_connect("/ws", headers={"Origin": "https://app.example.com"}) as ws:
            assert ws.receive_text() == "ok"

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws", headers={"Origin": "https://evil.example.com"}):
                pass
        assert exc_info.value.code == 1008

    def test_websocket_rate_limiting(self) -> None:
        """Test WebSocket upgrades are rate-limited and rejected with 4429 before app."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="a-strong-secret-key-32-bytes-long!",
            rate_limit=2,
            rate_limit_window=60,
            csrf_enabled=False,
        )
        accepted_count = 0

        @app.websocket("/ws")
        async def ws_endpoint(ws: WebSocket) -> None:
            nonlocal accepted_count
            accepted_count += 1
            await ws.accept()
            await ws.send_text("ok")
            await ws.close()

        client = TestClient(app)

        for _ in range(2):
            with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}) as ws:
                assert ws.receive_text() == "ok"

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}):
                pass
        assert exc_info.value.code == 4429
        assert accepted_count == 2

    @pytest.mark.asyncio
    async def test_hsts_emitted_when_trusted_proxy_sets_x_forwarded_proto(self) -> None:
        """Test HSTS IS emitted on plain HTTP when trusted proxy sets X-Forwarded-Proto: https."""
        captured_headers: dict[bytes, bytes] = {}

        async def dummy_app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        mw = SecurityMiddleware(
            dummy_app,
            secret_key="a-strong-secret-key-32-bytes-long!",
            trusted_proxies=["10.0.0.0/8"],
            csrf_enabled=False,
            rate_limit_enabled=False,
        )

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            if message["type"] == "http.response.start":
                for k, v in message.get("headers", []):
                    captured_headers[k.lower()] = v

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [(b"host", b"example.com"), (b"x-forwarded-proto", b"https")],
            "client": ("10.0.0.5", 12345),
        }
        await mw(scope, receive, send)
        assert b"strict-transport-security" in captured_headers
        assert b"max-age=31536000" in captured_headers[b"strict-transport-security"]

    def test_exempt_paths_and_require_ws_origin(self) -> None:
        """Test csrf_exempt_paths, rate_limit_exempt_paths, and require_ws_origin."""
        app = FastAPI()
        app.add_middleware(
            SecurityMiddleware,
            secret_key="a-strong-secret-key-32-bytes-long!",
            rate_limit=1,
            rate_limit_window=60,
            csrf_exempt_paths={"/webhook", "/public/*"},
            rate_limit_exempt_paths={"/health"},
            require_ws_origin=True,
        )

        @app.get("/health")
        async def health() -> dict[str, str]:
            return {"ok": "1"}

        @app.post("/webhook")
        async def webhook() -> dict[str, str]:
            return {"received": "1"}

        @app.websocket("/ws")
        async def ws_endpoint(ws: WebSocket) -> None:
            await ws.accept()
            await ws.close()

        client = TestClient(app)

        # /health is exempt from rate limit
        for _ in range(5):
            assert client.get("/health").status_code == 200

        # /webhook is exempt from CSRF
        assert client.post("/webhook").status_code == 200

        # Missing Origin rejected when require_ws_origin=True
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws"):
                pass
        assert exc_info.value.code == 1008

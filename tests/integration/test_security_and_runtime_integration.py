"""Comprehensive full-stack integration tests for security and runtime wiring.

Exercises cross-layer interactions across RefastApp, RefastRouter, Context,
SecurityMiddleware, SessionMiddleware, render_html_shell, extensions, uploads,
WebSocket protocol handling, and Theme validation.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from refast import Context, RefastApp
from refast.components import Button, Container, Text
from refast.extensions import Extension
from refast.security import CSRFConfig
from refast.session import MemorySessionStore
from refast.theme import Theme, ThemeColors
from refast.utils.temp_file_store import MemoryFileStore

SECRET = "integration-test-super-secret-key-32bytes!"


def _extract_csp_nonce(csp_header: str) -> str:
    """Extract the cryptographic nonce from a Content-Security-Policy header."""
    match = re.search(r"'nonce-([A-Za-z0-9+/_=-]+)'", csp_header)
    assert match is not None, f"No nonce found in CSP header: {csp_header!r}"
    return match.group(1)


class _DummyExtension(Extension):
    """Minimal Extension fixture backed by a temporary static directory."""

    name = "testext"
    version = "1.0.0"

    def __init__(self, static_dir: Path) -> None:
        super().__init__()
        self._static_dir = static_dir

    @property
    def static_path(self) -> Path:
        return self._static_dir


# ---------------------------------------------------------------------------
# 1. RefastApp.create_fastapi_app() & mount_to() — CSP, Nonce, Headers, Warnings
# ---------------------------------------------------------------------------


class TestAppFactoryAndSecurityHeaders:
    """Tests for create_fastapi_app, mount_to, CSP nonces, security headers, and warnings."""

    def test_get_root_emits_matching_csp_nonce_and_modern_headers(self) -> None:
        ui = RefastApp(title="Secure App", secret_key=SECRET, auto_discover_extensions=False)

        @ui.page("/")
        def home(ctx: Context):
            return Container(Text("Hello"))

        app = ui.create_fastapi_app()
        client = TestClient(app)

        # Plain HTTP request
        resp = client.get("http://testserver/")
        assert resp.status_code == 200

        csp = resp.headers["Content-Security-Policy"]
        nonce = _extract_csp_nonce(csp)

        # Verify script-src uses per-request nonce and does NOT contain unsafe-inline
        directives = {
            part.strip().split(" ", 1)[0]: part.strip()
            for part in csp.split(";")
            if part.strip()
        }
        assert "script-src" in directives
        assert f"'nonce-{nonce}'" in directives["script-src"]
        assert "'unsafe-inline'" not in directives["script-src"]

        # HTML shell must carry matching meta tag, script nonce, and style nonce
        html = resp.text
        assert f'<meta name="csp-nonce" content="{nonce}">' in html
        assert f'<script nonce="{nonce}">' in html
        assert f'<style nonce="{nonce}">' in html

        # Modern security headers
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        assert resp.headers["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in csp
        assert resp.headers["X-XSS-Protection"] == "0"
        assert "Strict-Transport-Security" not in resp.headers

        # Subsequent request gets a fresh unique nonce
        resp2 = client.get("http://testserver/")
        nonce2 = _extract_csp_nonce(resp2.headers["Content-Security-Policy"])
        assert nonce2 != nonce
        assert f'<meta name="csp-nonce" content="{nonce2}">' in resp2.text

        # HTTPS request emits HSTS
        https_resp = client.get("https://testserver/")
        assert https_resp.status_code == 200
        hsts = https_resp.headers.get("Strict-Transport-Security", "")
        assert "max-age=" in hsts
        assert "includeSubDomains" in hsts

    def test_mount_to_aligns_x_frame_options_sameorigin_with_frame_ancestors(self) -> None:
        ui = RefastApp(title="Embedded App", secret_key=SECRET, auto_discover_extensions=False)

        @ui.page("/")
        def home(ctx: Context):
            return Text("Embedded")

        fastapi_app = FastAPI()

        @fastapi_app.get("/health")
        async def health():
            return {"ok": True}

        returned = ui.mount_to(
            fastapi_app,
            prefix="/ui",
            security_kwargs={"x_frame_options": "SAMEORIGIN"},
        )
        assert returned is fastapi_app

        client = TestClient(fastapi_app)
        assert client.get("/health").json() == {"ok": True}

        resp = client.get("/ui/")
        assert resp.status_code == 200
        assert resp.headers["X-Frame-Options"] == "SAMEORIGIN"
        assert "frame-ancestors 'self'" in resp.headers["Content-Security-Policy"]

    def test_ephemeral_secret_key_warning_when_none(self) -> None:
        ui = RefastApp(title="No Secret", secret_key=None, auto_discover_extensions=False)

        @ui.page("/")
        def home(ctx: Context):
            return Text("Hi")

        with pytest.warns(UserWarning, match="no secret_key configured"):
            app = ui.create_fastapi_app()

        resp = TestClient(app).get("/")
        assert resp.status_code == 200
        assert "Content-Security-Policy" in resp.headers

    def test_multiworker_memory_store_warnings(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("WEB_CONCURRENCY", "4")
        ui = RefastApp(title="MultiWorker", secret_key=SECRET, auto_discover_extensions=False)

        @ui.page("/")
        def home(ctx: Context):
            return Text("Hi")

        with pytest.warns(UserWarning) as record:
            ui.create_fastapi_app()

        messages = [str(w.message) for w in record]
        assert any("MemorySessionStore" in m and "WEB_CONCURRENCY=4" in m for m in messages)
        assert any("MemoryFileStore" in m and "WEB_CONCURRENCY=4" in m for m in messages)


# ---------------------------------------------------------------------------
# 2. End-to-End Session Flow (HTTP <-> WebSocket, Tampering, Regenerate, Destroy)
# ---------------------------------------------------------------------------


class TestEndToEndSessionFlow:
    """Tests full HTTP <-> WebSocket session sharing and cookie lifecycle."""

    def test_http_to_websocket_and_back_to_http_session_persistence(self) -> None:
        store = MemorySessionStore()
        ui = RefastApp(title="Session App", secret_key=SECRET, auto_discover_extensions=False)

        observed: dict[str, object] = {}

        async def set_ws_flag(ctx: Context) -> None:
            observed["cb_user"] = ctx.session.get("user")
            ctx.session.set("ws_flag", True)
            await ctx.show_toast("updated")

        @ui.page("/")
        def home(ctx: Context):
            observed["page_user"] = ctx.session.get("user")
            return Button("Set Flag", id="flag-btn", on_click=ctx.callback(set_ws_flag))

        app = FastAPI()

        @app.get("/api/login")
        async def login(request: Request):
            request.state.session.set("user", "alice")
            return {"logged_in": "alice"}

        @app.get("/api/me")
        async def me(request: Request):
            return {
                "user": request.state.session.get("user"),
                "ws_flag": request.state.session.get("ws_flag"),
            }

        ui.mount_to(app, session_store=store)
        client = TestClient(app)

        # 1. HTTP route sets session and issues signed cookie
        login_resp = client.get("http://testserver/api/login")
        assert login_resp.status_code == 200
        cookie_val = login_resp.cookies.get("refast_session")
        assert cookie_val and "." in cookie_val

        # 2. WebSocket connects carrying the signed cookie
        with client.websocket_connect(
            "/ws",
            headers={"Origin": "http://testserver"},
        ) as ws:
            ws.send_json({"type": "store_init", "data": {}, "path": "/"})
            page_msg = ws.receive_json()
            assert page_msg["type"] == "page_render"
            store_ready = ws.receive_json()
            assert store_ready["type"] == "store_ready"

            # @ui.page saw HTTP session user="alice"
            assert observed["page_user"] == "alice"

            cb_id = page_msg["component"]["props"]["on_click"]["callbackId"]
            ws.send_json({"type": "callback", "callbackId": cb_id, "data": {}})
            toast_msg = ws.receive_json()
            assert toast_msg["type"] == "toast"
            assert observed["cb_user"] == "alice"

            # 3. Even BEFORE WebSocket closes, HTTP route reads ws_flag=True
            me_during_ws = client.get("http://testserver/api/me")
            assert me_during_ws.status_code == 200
            assert me_during_ws.json() == {"user": "alice", "ws_flag": True}

        # 4. After WebSocket disconnects, session still holds both values
        me_after_ws = client.get("http://testserver/api/me")
        assert me_after_ws.status_code == 200
        assert me_after_ws.json() == {"user": "alice", "ws_flag": True}

    def test_tampered_cookie_rejected_regenerate_rotates_and_destroy_clears(self) -> None:
        store = MemorySessionStore()
        ui = RefastApp(title="Lifecycle App", secret_key=SECRET, auto_discover_extensions=False)

        @ui.page("/")
        def home(ctx: Context):
            return Text("ok")

        app = FastAPI()

        @app.get("/api/login")
        async def login(request: Request):
            request.state.session.set("user", "alice")
            return {"sid": request.state.session.id}

        @app.get("/api/rotate")
        async def rotate(request: Request):
            old_id = request.state.session.id
            new_id = await request.state.session.regenerate()
            return {"old_id": old_id, "new_id": new_id, "user": request.state.session.get("user")}

        @app.get("/api/logout")
        async def logout(request: Request):
            await request.state.session.destroy()
            return {"destroyed": request.state.session.is_destroyed}

        @app.get("/api/me")
        async def me(request: Request):
            return {"user": request.state.session.get("user"), "sid": request.state.session.id}

        ui.mount_to(app, session_store=store)
        client = TestClient(app)

        # Login -> receive signed session cookie
        r_login = client.get("http://testserver/api/login")
        orig_cookie = r_login.cookies["refast_session"]
        orig_sid = r_login.json()["sid"]

        # Tampered cookie is rejected -> fresh empty session
        tampered_client = TestClient(app)
        tampered_client.cookies.set("refast_session", f"{orig_sid}.forgedsignature")
        r_tampered = tampered_client.get("http://testserver/api/me")
        assert r_tampered.json()["user"] is None
        assert r_tampered.json()["sid"] != orig_sid

        # Regenerate -> rotates cookie and preserves data while deleting old ID
        r_rotate = client.get("http://testserver/api/rotate")
        rotated_data = r_rotate.json()
        assert rotated_data["old_id"] == orig_sid
        assert rotated_data["new_id"] != orig_sid
        assert rotated_data["user"] == "alice"
        rotated_cookie = r_rotate.cookies["refast_session"]
        assert rotated_cookie != orig_cookie

        # Old cookie no longer loads a session
        old_client = TestClient(app)
        old_client.cookies.set("refast_session", orig_cookie)
        assert old_client.get("http://testserver/api/me").json()["user"] is None

        # Rotated cookie still has user="alice"
        assert client.get("http://testserver/api/me").json()["user"] == "alice"

        # Destroy -> clears cookie (Max-Age=0) and does NOT resurrect
        r_logout = client.get("http://testserver/api/logout")
        assert r_logout.json() == {"destroyed": True}
        set_cookie_headers = r_logout.headers.get_list("set-cookie")
        session_clear_headers = [h for h in set_cookie_headers if "refast_session=" in h]
        assert session_clear_headers
        assert any("max-age=0" in h.lower() for h in session_clear_headers)

        # Replaying destroyed cookie does not resurrect session
        replay_client = TestClient(app)
        replay_client.cookies.set("refast_session", rotated_cookie)
        assert replay_client.get("http://testserver/api/me").json()["user"] is None

    def test_websocket_session_destroy_does_not_resurrect(self) -> None:
        store = MemorySessionStore()
        ui = RefastApp(title="WS Destroy App", secret_key=SECRET, auto_discover_extensions=False)

        async def do_logout(ctx: Context) -> None:
            await ctx.session.destroy()
            await ctx.show_toast("logged out")

        @ui.page("/")
        def home(ctx: Context):
            return Button("Logout", on_click=ctx.callback(do_logout))

        app = FastAPI()

        @app.get("/api/login")
        async def login(request: Request):
            request.state.session.set("user", "bob")
            return {"ok": True}

        @app.get("/api/me")
        async def me(request: Request):
            return {"user": request.state.session.get("user")}

        ui.mount_to(app, session_store=store)
        client = TestClient(app)

        client.get("http://testserver/api/login")
        assert client.get("http://testserver/api/me").json() == {"user": "bob"}

        with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}) as ws:
            ws.send_json({"type": "store_init", "data": {}, "path": "/"})
            page_msg = ws.receive_json()
            assert ws.receive_json()["type"] == "store_ready"

            cb_id = page_msg["component"]["props"]["on_click"]["callbackId"]
            ws.send_json({"type": "callback", "callbackId": cb_id, "data": {}})
            assert ws.receive_json()["type"] == "toast"

        # After WS closes, destroyed session must NOT have been re-saved
        assert client.get("http://testserver/api/me").json() == {"user": None}


# ---------------------------------------------------------------------------
# 3. CSWSH, Server-Pinned bound_args & Client Event Forgery
# ---------------------------------------------------------------------------


class TestWebSocketSecurity:
    """Tests CSWSH origin checks, server-pinned bound_args, and event allowlisting."""

    def test_cswsh_cross_origin_rejected_same_origin_accepted(self) -> None:
        ui = RefastApp(title="CSWSH App", secret_key=SECRET, auto_discover_extensions=False)

        @ui.page("/")
        def home(ctx: Context):
            return Text("ok")

        app = ui.create_fastapi_app()
        client = TestClient(app)

        # Cross-origin upgrade rejected with 1008 BEFORE accept
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws", headers={"Origin": "https://evil.example"}):
                pass
        assert exc_info.value.code == 1008

        # Same-origin upgrade succeeds
        with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}) as ws:
            ws.send_json({"type": "ping", "ts": 123.45})
            assert ws.receive_json() == {"type": "pong", "ts": 123.45}

    def test_explicit_allowed_origins_wired_to_security_middleware(self) -> None:
        ui = RefastApp(
            title="Allowed Origins App",
            secret_key=SECRET,
            allowed_origins=["https://trusted.example"],
            auto_discover_extensions=False,
        )

        @ui.page("/")
        def home(ctx: Context):
            return Text("ok")

        app = ui.create_fastapi_app()
        client = TestClient(app)

        with client.websocket_connect(
            "/ws", headers={"Origin": "https://trusted.example"}
        ) as ws:
            ws.send_json({"type": "ping", "ts": 1.0})
            assert ws.receive_json() == {"type": "pong", "ts": 1.0}

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws", headers={"Origin": "https://evil.example"}):
                pass
        assert exc_info.value.code == 1008

    def test_server_pinned_bound_args_cannot_be_tampered_over_ws(self) -> None:
        ui = RefastApp(title="BoundArgs App", secret_key=SECRET, auto_discover_extensions=False)
        received: dict[str, object] = {}

        async def handle_action(
            ctx: Context,
            item_id: int,
            role: str,
            note: str = "",
            injected: str = "safe-default",
        ) -> None:
            received["item_id"] = item_id
            received["role"] = role
            received["note"] = note
            received["injected"] = injected
            await ctx.show_toast("done")

        @ui.page("/")
        def home(ctx: Context):
            return Button(
                "Act",
                on_click=ctx.callback(
                    handle_action,
                    props=["note"],
                    item_id=42,
                    role="viewer",
                ),
            )

        app = ui.create_fastapi_app()
        client = TestClient(app)

        with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}) as ws:
            ws.send_json({"type": "store_init", "data": {}, "path": "/"})
            page_msg = ws.receive_json()
            assert ws.receive_json()["type"] == "store_ready"

            cb_id = page_msg["component"]["props"]["on_click"]["callbackId"]

            # Attacker attempts to overwrite server-pinned item_id/role and smuggle disallowed prop
            ws.send_json(
                {
                    "type": "callback",
                    "callbackId": cb_id,
                    "data": {
                        "item_id": 9999,
                        "role": "admin",
                        "note": "hello",
                        "injected": "pwned",
                    },
                    "eventData": {
                        "item_id": 1,
                        "role": "superadmin",
                    },
                }
            )
            assert ws.receive_json()["type"] == "toast"

        assert received == {
            "item_id": 42,
            "role": "viewer",
            "note": "hello",
            "injected": "safe-default",
        }

    def test_unauthenticated_ws_event_forgery_blocked_unless_allow_client(self) -> None:
        ui = RefastApp(title="Events App", secret_key=SECRET, auto_discover_extensions=False)
        calls: list[tuple[str, dict]] = []

        @ui.on("internal:bill")
        async def internal_bill(ctx: Context, event) -> None:
            calls.append(("internal:bill", event.data))

        @ui.on("chat:ping", allow_client=True)
        async def chat_ping(ctx: Context, event) -> None:
            calls.append(("chat:ping", event.data))
            await ctx.show_toast("pong")

        @ui.page("/")
        def home(ctx: Context):
            return Text("ok")

        app = ui.create_fastapi_app()
        client = TestClient(app)

        with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}) as ws:
            # Forged internal event must NOT invoke handler
            ws.send_json(
                {"type": "event", "eventType": "internal:bill", "data": {"amount": 99999}}
            )
            # Client-allowed event MUST invoke handler
            ws.send_json({"type": "event", "eventType": "chat:ping", "data": {"msg": "hi"}})
            toast = ws.receive_json()
            assert toast["type"] == "toast"
            assert toast["message"] == "pong"

        assert calls == [("chat:ping", {"msg": "hi"})]


# ---------------------------------------------------------------------------
# 4. Extension Static Path Traversal & Reflected XSS
# ---------------------------------------------------------------------------


class TestExtensionStaticHardening:
    """Tests extension static traversal blocking and XSS-safe 404 responses."""

    def test_extension_path_traversal_and_xss_404(self, tmp_path: Path) -> None:
        ext_dir = tmp_path / "ext_static"
        ext_dir.mkdir()
        (ext_dir / "widget.js").write_text("console.log('ok');", encoding="utf-8")

        ui = RefastApp(
            title="Ext App",
            secret_key=SECRET,
            extensions=[_DummyExtension(ext_dir)],
            auto_discover_extensions=False,
        )

        @ui.page("/")
        def home(ctx: Context):
            return Text("ok")

        app = ui.create_fastapi_app()
        client = TestClient(app)

        # Legitimate asset works
        ok_resp = client.get("/static/ext/testext/widget.js")
        assert ok_resp.status_code == 200
        assert "console.log('ok')" in ok_resp.text

        # Path traversal attempts return 404
        for bad_path in (
            "/static/ext/testext//etc/passwd",
            "/static/ext/testext/..%2f..%2fetc%2fpasswd",
            "/static/ext/testext/..\\..\\etc\\passwd",
        ):
            r = client.get(bad_path)
            assert r.status_code == 404, f"Expected 404 for {bad_path}, got {r.status_code}"

        # 404 responses must NEVER reflect unescaped <script> tags
        xss_ext = client.get("/static/ext/%3Cscript%3Ealert(1)%3C/script%3E/a.js")
        assert xss_ext.status_code == 404
        assert "<script>" not in xss_ext.text

        xss_file = client.get("/static/ext/testext/%3Cscript%3Ealert(1)%3C/script%3E")
        assert xss_file.status_code == 404
        assert "<script>" not in xss_file.text


# ---------------------------------------------------------------------------
# 5. File Upload CSRF Enforcement, Streaming 413, and Inline File Sandbox CSP
# ---------------------------------------------------------------------------


class TestUploadAndFileServingIntegration:
    """Tests upload CSRF enforcement, streaming 413, and /api/file inline sandbox CSP."""

    def test_upload_csrf_403_and_200_streaming_413_and_inline_sandbox_csp(self) -> None:
        file_store = MemoryFileStore(max_size_bytes=512)
        ui = RefastApp(
            title="Upload App",
            secret_key=SECRET,
            file_store=file_store,
            max_upload_size=1024,
            auto_discover_extensions=False,
        )

        @ui.page("/")
        def home(ctx: Context):
            return Text("ok")

        app = ui.create_fastapi_app(
            security_kwargs={"csrf_config": CSRFConfig(cookie_secure=False)}
        )
        client = TestClient(app)

        # GET / issues csrf_token cookie (anonymous session)
        get_resp = client.get("http://testserver/")
        assert get_resp.status_code == 200
        csrf_token = get_resp.cookies["csrf_token"]

        # 1. POST /api/upload without X-CSRF-Token -> 403
        no_csrf_resp = client.post(
            "http://testserver/api/upload",
            files=[("files", ("hello.txt", b"hello world", "text/plain"))],
        )
        assert no_csrf_resp.status_code == 403
        assert "CSRF validation failed" in no_csrf_resp.text

        # 2. POST /api/upload with valid X-CSRF-Token -> 200
        ok_resp = client.post(
            "http://testserver/api/upload",
            headers={"X-CSRF-Token": csrf_token},
            files=[("files", ("hello.txt", b"hello world", "text/plain"))],
        )
        assert ok_resp.status_code == 200
        uploaded = ok_resp.json()["files"]
        assert len(uploaded) == 1
        assert uploaded[0]["name"] == "hello.txt"

        # 3. Oversized file exceeds per-file limit -> streaming 413 + rollback
        big_resp = client.post(
            "http://testserver/api/upload",
            headers={"X-CSRF-Token": csrf_token},
            files=[
                ("files", ("small.txt", b"ok", "text/plain")),
                ("files", ("huge.bin", b"A" * 2048, "application/octet-stream")),
            ],
        )
        assert big_resp.status_code == 413

        # 4. Inline stored file serves Content-Security-Policy: sandbox
        import asyncio

        inline_info = asyncio.run(
            file_store.store_file(
                b"<h1>Preview</h1>",
                "preview.html",
                "text/html",
                inline=True,
                user_upload=False,
            )
        )
        file_resp = client.get(f"http://testserver/api/file/{inline_info.id}")
        assert file_resp.status_code == 200
        assert file_resp.headers["X-Content-Type-Options"] == "nosniff"
        assert "inline;" in file_resp.headers["Content-Disposition"]
        assert file_resp.headers["Content-Security-Policy"] == "sandbox"

    def test_upload_csrf_with_authenticated_session(self) -> None:
        ui = RefastApp(title="Auth Upload", secret_key=SECRET, auto_discover_extensions=False)

        @ui.page("/")
        def home(ctx: Context):
            return Text("ok")

        app = FastAPI()

        @app.get("/api/login")
        async def login(request: Request):
            request.state.session.set("user", "alice")
            return {"ok": True}

        ui.mount_to(
            app,
            security_kwargs={"csrf_config": CSRFConfig(cookie_secure=False)},
        )
        client = TestClient(app)

        # Login sets refast_session AND binds csrf_token to that session
        r_login = client.get("http://testserver/api/login")
        assert r_login.status_code == 200
        csrf_token = r_login.cookies["csrf_token"]

        # Upload succeeds with session-bound CSRF token
        r_ok = client.post(
            "http://testserver/api/upload",
            headers={"X-CSRF-Token": csrf_token},
            files=[("files", ("doc.txt", b"secret", "text/plain"))],
        )
        assert r_ok.status_code == 200

        # Upload fails without token
        r_fail = client.post(
            "http://testserver/api/upload",
            files=[("files", ("doc.txt", b"secret", "text/plain"))],
        )
        assert r_fail.status_code == 403


# ---------------------------------------------------------------------------
# 6. NaN/Infinity JSON Safety, WS Resilience, Heartbeat, Subscribe/Unsubscribe
# ---------------------------------------------------------------------------


class TestRuntimeResilienceAndSerialization:
    """Tests NaN/Inf sanitization, malformed WS JSON cleanup, ping/pong, and channels."""

    def test_nan_and_infinity_render_cleanly_on_http_and_ws(self) -> None:
        ui = RefastApp(title="Math App", secret_key=SECRET, auto_discover_extensions=False)

        @ui.page("/")
        def home(ctx: Context):
            return Container(
                Text("Metrics"),
                extra_props={
                    "nanVal": math.nan,
                    "infVal": math.inf,
                    "negInfVal": -math.inf,
                    "nested": [1.5, float("nan"), {"limit": float("inf")}],
                },
            )

        app = ui.create_fastapi_app()
        client = TestClient(app)

        # /api/page must return 200 valid JSON with None replacing NaN/Inf
        api_resp = client.get("/api/page?path=/")
        assert api_resp.status_code == 200
        tree = api_resp.json()
        assert tree["props"]["nanVal"] is None
        assert tree["props"]["infVal"] is None
        assert tree["props"]["negInfVal"] is None
        assert tree["props"]["nested"] == [1.5, None, {"limit": None}]

        # WebSocket page_render must also return clean JSON
        with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}) as ws:
            ws.send_json({"type": "store_init", "data": {}, "path": "/"})
            page_msg = ws.receive_json()
            assert page_msg["type"] == "page_render"
            assert page_msg["component"]["props"]["nanVal"] is None
            assert page_msg["component"]["props"]["infVal"] is None
            assert page_msg["component"]["props"]["negInfVal"] is None
            assert ws.receive_json()["type"] == "store_ready"

    def test_malformed_ws_json_no_leak_heartbeat_and_subscribe_unsubscribe(self) -> None:
        ui = RefastApp(title="WS Resilience", secret_key=SECRET, auto_discover_extensions=False)

        @ui.page("/")
        def home(ctx: Context):
            return Text("ok")

        app = ui.create_fastapi_app()
        client = TestClient(app)

        with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}) as ws:
            # 1. Malformed JSON returns validation_error without crashing loop
            ws.send_text("{not valid json")
            err = ws.receive_json()
            assert err["type"] == "validation_error"

            # 2. Heartbeat ping -> pong
            ws.send_json({"type": "ping", "ts": 98765.4321})
            pong = ws.receive_json()
            assert pong == {"type": "pong", "ts": 98765.4321}

            # 3. Subscribe / unsubscribe accepted cleanly and tracked on context
            ws.send_json({"type": "subscribe", "channel": "room:lobby"})
            ws.send_json({"type": "subscribe", "eventType": "room:alerts"})
            ws.send_json({"type": "ping", "ts": 2.0})
            assert ws.receive_json() == {"type": "pong", "ts": 2.0}

            assert len(ui.active_contexts) == 1
            active_ctx = ui.active_contexts[0]
            assert "room:lobby" in active_ctx._channels
            assert "room:alerts" in active_ctx._channels

            ws.send_json({"type": "unsubscribe", "channel": "room:lobby"})
            ws.send_json({"type": "ping", "ts": 3.0})
            assert ws.receive_json() == {"type": "pong", "ts": 3.0}
            assert "room:lobby" not in active_ctx._channels
            assert "room:alerts" in active_ctx._channels

        # After disconnect, _websocket_contexts must be completely cleaned up
        assert ui.active_contexts == []
        assert ui._router is not None
        assert len(ui._router._websocket_contexts) == 0


# ---------------------------------------------------------------------------
# 7. Theme CSS Injection Defense
# ---------------------------------------------------------------------------


class TestThemeCSSInjectionDefense:
    """Tests that Theme / ThemeColors reject CSS breakout payloads."""

    def test_theme_rejects_style_script_injection(self) -> None:
        with pytest.raises(ValueError):
            Theme(
                light=ThemeColors(
                    primary="red; } </style><script>alert(1)</script><style> :root {"
                )
            )

        with pytest.raises(ValueError):
            Theme(radius="0.5rem; </style><script>alert(1)</script>")

        with pytest.raises(ValueError):
            Theme(font_family="Inter; @import url(https://evil.example/x.css)")

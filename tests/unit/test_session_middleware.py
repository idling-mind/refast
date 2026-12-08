"""Tests for pure ASGI SessionMiddleware."""

import logging

import pytest
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.testclient import TestClient

from refast.session.middleware import SessionMiddleware, get_session
from refast.session.session import Session
from refast.session.stores.memory import MemorySessionStore


class TestSessionMiddleware:
    """Tests for SessionMiddleware class."""

    @pytest.fixture
    def store(self):
        """Create a memory store fixture."""
        return MemorySessionStore()

    @pytest.fixture
    def app_with_session(self, store):
        """Create a FastAPI app with session middleware."""
        app = FastAPI()
        app.add_middleware(SessionMiddleware, store=store, secret_key="test-secret-key")

        @app.get("/set/{key}/{value}")
        async def set_value(request: Request, key: str, value: str):
            request.state.session.set(key, value)
            return {"set": key}

        @app.get("/get/{key}")
        async def get_value(request: Request, key: str):
            return {"value": request.state.session.get(key)}

        @app.get("/id")
        async def get_session_id(request: Request):
            return {"session_id": request.state.session.id}

        @app.post("/destroy")
        async def destroy_session(request: Request):
            await request.state.session.destroy()
            return {"destroyed": True}

        @app.post("/regenerate")
        async def regenerate_session(request: Request):
            old_id = request.state.session.id
            new_id = await request.state.session.regenerate()
            return {"old_id": old_id, "new_id": new_id}

        @app.post("/fail-after-set")
        async def fail_after_set(request: Request):
            request.state.session.set("attempts", request.state.session.get("attempts", 0) + 1)
            raise HTTPException(status_code=401, detail="Invalid credentials")

        @app.websocket("/ws")
        async def ws_endpoint(websocket: WebSocket):
            await websocket.accept()
            session: Session = websocket.state.session
            user = session.get("name")
            await websocket.send_json({"session_id": session.id, "name": user})
            msg = await websocket.receive_json()
            if msg.get("action") == "set":
                session.set(msg["key"], msg["value"])
            elif msg.get("action") == "destroy":
                await session.destroy()
            await websocket.send_json({"ok": True})
            await websocket.close()

        return app

    def test_session_available(self, app_with_session):
        """Test session is available on request."""
        client = TestClient(app_with_session)
        response = client.get("/id")
        assert response.status_code == 200
        assert "session_id" in response.json()

    def test_session_cookie_set_on_modification(self, app_with_session):
        """Test session cookie is set when session is modified."""
        client = TestClient(app_with_session)
        response = client.get("/set/foo/bar")
        assert "refast_session" in response.cookies
        # Cookie must be signed (<session_id>.<sig>)
        cookie_val = response.cookies["refast_session"]
        assert "." in cookie_val

    def test_unmodified_anonymous_session_does_not_set_cookie(self, app_with_session):
        """Unmodified anonymous responses must not emit phantom Set-Cookie headers."""
        client = TestClient(app_with_session)
        response = client.get("/get/anything")
        assert response.status_code == 200
        assert "refast_session" not in response.cookies
        assert "set-cookie" not in response.headers

    def test_session_persists(self, app_with_session):
        """Test session data persists across requests."""
        client = TestClient(app_with_session)

        response = client.get("/set/name/Alice")
        assert response.status_code == 200

        response = client.get("/get/name")
        assert response.json()["value"] == "Alice"
        # Read-only request on existing session should not re-emit Set-Cookie
        assert "set-cookie" not in response.headers

    def test_session_id_persists(self, app_with_session):
        """Test session ID persists across requests when data is set."""
        client = TestClient(app_with_session)

        response1 = client.get("/set/test/value")
        assert response1.status_code == 200

        response2 = client.get("/id")
        session_id_1 = response2.json()["session_id"]

        response3 = client.get("/id")
        session_id_2 = response3.json()["session_id"]

        assert session_id_1 == session_id_2

    def test_new_session_without_cookie(self, app_with_session):
        """Test new session is created without cookie."""
        client = TestClient(app_with_session, cookies={})
        response = client.get("/id")
        assert response.status_code == 200
        assert response.json()["session_id"] is not None

    def test_tampered_or_unsigned_cookie_rejected(self, app_with_session, store):
        """Unsigned, tampered, or malformed cookies must never load an existing session."""
        client = TestClient(app_with_session)
        client.get("/set/secret/classified")
        real_id = client.get("/id").json()["session_id"]
        signed_cookie = client.cookies["refast_session"]

        # 1. Raw unsigned session ID
        attacker = TestClient(app_with_session, cookies={"refast_session": real_id})
        assert attacker.get("/get/secret").json()["value"] is None

        # 2. Tampered signature
        bad_sig = signed_cookie[:-4] + "AAAA"
        attacker2 = TestClient(app_with_session, cookies={"refast_session": bad_sig})
        assert attacker2.get("/get/secret").json()["value"] is None

        # 3. Overly long / invalid chars / traversal
        for payload in ["../etc/passwd.sig", "a" * 300 + ".sig", "short.sig", "bad\r\nid.sig"]:
            attacker_x = TestClient(app_with_session, cookies={"refast_session": payload})
            assert attacker_x.get("/get/secret").json()["value"] is None

    def test_destroy_deletes_cookie_and_prevents_resurrection(self, app_with_session, store):
        """destroy() emits Max-Age=0 cookie deletion and never re-saves session."""
        client = TestClient(app_with_session)
        client.get("/set/name/Alice")
        sid = client.get("/id").json()["session_id"]

        resp = client.post("/destroy")
        assert resp.status_code == 200
        set_cookie = resp.headers.get("set-cookie", "").lower()
        assert "max-age=0" in set_cookie
        assert store.session_count() == 0

        # Subsequent request must not see old data or old session ID
        resp2 = client.get("/get/name")
        assert resp2.json()["value"] is None
        assert client.get("/id").json()["session_id"] != sid

    def test_regenerate_rotates_session_id_and_cookie(self, app_with_session, store):
        """regenerate() rotates ID, deletes old store entry, and sets new signed cookie."""
        client = TestClient(app_with_session)
        client.get("/set/name/Alice")
        old_cookie = client.cookies["refast_session"]

        resp = client.post("/regenerate")
        assert resp.status_code == 200
        body = resp.json()
        assert body["old_id"] != body["new_id"]
        assert "refast_session" in resp.cookies
        assert resp.cookies["refast_session"] != old_cookie
        assert store.session_count() == 1

        # Data survives rotation
        assert client.get("/get/name").json()["value"] == "Alice"

    def test_http_exception_still_saves_session_mutations(self, app_with_session):
        """Session mutations made before raising HTTPException must be persisted."""
        client = TestClient(app_with_session)
        resp1 = client.post("/fail-after-set")
        assert resp1.status_code == 401
        assert "refast_session" in resp1.cookies

        resp2 = client.get("/get/attempts")
        assert resp2.json()["value"] == 1

    def test_read_only_existing_session_touches_store(self):
        """Read-only request on an existing session calls store.touch()."""
        touched: list[tuple[str, int | None]] = []

        class TrackingStore(MemorySessionStore):
            async def touch(self, session_id: str, ttl: int | None = None) -> bool:
                touched.append((session_id, ttl))
                return await super().touch(session_id, ttl=ttl)

        store = TrackingStore()
        app = FastAPI()
        app.add_middleware(SessionMiddleware, store=store, secret_key="s", cookie_max_age=900)

        @app.get("/set")
        async def set_v(request: Request):
            request.state.session.set("k", "v")
            return {"ok": True}

        @app.get("/read")
        async def read_v(request: Request):
            return {"k": request.state.session.get("k")}

        client = TestClient(app)
        client.get("/set")
        assert touched == []

        resp = client.get("/read")
        assert resp.json()["k"] == "v"
        assert len(touched) == 1
        assert touched[0][1] == 900

    def test_websocket_receives_verified_session_and_persists_mutations(self, app_with_session):
        """Pure ASGI SessionMiddleware attaches session to WebSocket scope and saves on close."""
        client = TestClient(app_with_session)
        client.get("/set/name/Alice")
        sid = client.get("/id").json()["session_id"]

        with client.websocket_connect("/ws") as ws:
            hello = ws.receive_json()
            assert hello["session_id"] == sid
            assert hello["name"] == "Alice"
            ws.send_json({"action": "set", "key": "ws_key", "value": "from_ws"})
            assert ws.receive_json() == {"ok": True}

        # Mutation made over WebSocket must be visible on subsequent HTTP request
        assert client.get("/get/ws_key").json()["value"] == "from_ws"

    def test_websocket_destroy_does_not_resurrect(self, app_with_session, store):
        """Destroying a session inside a WebSocket handler deletes it permanently."""
        client = TestClient(app_with_session)
        client.get("/set/name/Alice")
        assert store.session_count() == 1

        with client.websocket_connect("/ws") as ws:
            ws.receive_json()
            ws.send_json({"action": "destroy"})
            assert ws.receive_json() == {"ok": True}

        assert store.session_count() == 0
        assert client.get("/get/name").json()["value"] is None


class TestGetSessionDependency:
    """Tests for get_session dependency."""

    @pytest.fixture
    def app_with_dependency(self):
        """Create app using get_session dependency."""
        app = FastAPI()
        store = MemorySessionStore()
        app.add_middleware(SessionMiddleware, store=store, secret_key="dep-secret")

        @app.get("/session-id")
        async def get_id(session: Session = Depends(get_session)):
            return {"id": session.id}

        @app.get("/set/{key}/{value}")
        async def set_val(key: str, value: str, session: Session = Depends(get_session)):
            session.set(key, value)
            return {"set": key}

        @app.get("/get/{key}")
        async def get_val(key: str, session: Session = Depends(get_session)):
            return {"value": session.get(key)}

        @app.websocket("/ws-dep")
        async def ws_dep(websocket: WebSocket, session: Session = Depends(get_session)):
            await websocket.accept()
            await websocket.send_json({"foo": session.get("foo")})
            await websocket.close()

        return app

    def test_dependency_works(self, app_with_dependency):
        """Test get_session dependency works."""
        client = TestClient(app_with_dependency)
        response = client.get("/session-id")
        assert response.status_code == 200
        assert "id" in response.json()

    def test_dependency_set_get(self, app_with_dependency):
        """Test set and get via dependency."""
        client = TestClient(app_with_dependency)

        response = client.get("/set/foo/bar")
        assert response.status_code == 200

        response = client.get("/get/foo")
        assert response.json()["value"] == "bar"

    def test_dependency_works_on_websocket(self, app_with_dependency):
        """Test get_session dependency works on WebSocket endpoints."""
        client = TestClient(app_with_dependency)
        client.get("/set/foo/bar")
        with client.websocket_connect("/ws-dep") as ws:
            assert ws.receive_json() == {"foo": "bar"}


class TestSessionMiddlewareOptions:
    """Tests for middleware configuration options."""

    def test_custom_cookie_name(self):
        """Test custom cookie name is emitted when session is modified."""
        app = FastAPI()
        store = MemorySessionStore()
        app.add_middleware(
            SessionMiddleware,
            store=store,
            cookie_name="my_session",
            secret_key="custom-secret",
        )

        @app.get("/")
        async def home(request: Request):
            request.state.session.set("visited", True)
            return {"ok": True}

        client = TestClient(app)
        response = client.get("/")
        assert "my_session" in response.cookies

    def test_default_store_and_ephemeral_secret_warning(self, caplog):
        """Missing secret_key logs a warning and still signs cookies with an ephemeral secret."""
        app = FastAPI()
        with caplog.at_level(logging.WARNING):
            app.add_middleware(SessionMiddleware)

            @app.get("/")
            async def home(request: Request):
                request.state.session.set("test", "value")
                return {"ok": True}

            client = TestClient(app)
            response = client.get("/")

        assert response.status_code == 200
        assert "." in response.cookies["refast_session"]
        assert any("ephemeral" in rec.message.lower() for rec in caplog.records)

    def test_cookie_secure_auto_and_explicit(self):
        """cookie_secure=None sets Secure on https; cookie_secure=True always sets Secure."""
        app = FastAPI()
        app.add_middleware(
            SessionMiddleware,
            store=MemorySessionStore(),
            secret_key="sec",
            cookie_secure=None,
        )

        @app.get("/set")
        async def set_val(request: Request):
            request.state.session.set("a", 1)
            return {"ok": True}

        http_client = TestClient(app, base_url="http://testserver")
        r_http = http_client.get("/set")
        assert "secure" not in r_http.headers["set-cookie"].lower()

        https_client = TestClient(app, base_url="https://testserver")
        r_https = https_client.get("/set")
        assert "secure" in r_https.headers["set-cookie"].lower()

    @pytest.mark.asyncio
    async def test_corrupted_store_entry_handled_gracefully(self):
        """Corrupted session dict in store falls back cleanly to a fresh session."""
        store = MemorySessionStore()
        app = FastAPI()
        mw = SessionMiddleware(app, store=store, secret_key="corrupt-secret")
        bad_sid = "valid_session_id_1234567890"
        await store.set(bad_sid, {"corrupted": True})

        signed = mw._sign_session_id(bad_sid)
        verified = mw._verify_cookie_value(signed)
        assert verified == bad_sid

        session, loaded = await mw._load_session(verified)
        assert loaded is False
        assert session.id != bad_sid

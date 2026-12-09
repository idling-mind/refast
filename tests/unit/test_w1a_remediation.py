"""Comprehensive unit & security regression tests for Wave 1-A remediation."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError
from starlette.websockets import WebSocketDisconnect

from refast import RefastApp
from refast.components import Button, Container, Text
from refast.context import Context, RegisteredCallback
from refast.extensions.base import Extension
from refast.router import _filter_callback_kwargs, _filter_error_handler_kwargs
from refast.session.session import Session
from refast.theme import Theme
from refast.utils.json_safe import sanitize_json_value
from refast.utils.temp_file_store import DiskFileStore, MemoryFileStore
from refast.utils.url import sanitize_url


def _extract_callback_ids(component: dict) -> list[str]:
    return re.findall(r'"callbackId":\s*"([^"]+)"', json.dumps(component))


# =============================================================================
# CRIT-01: CSWSH Origin Validation & ws_auth_hook
# =============================================================================


class TestCrit01WebSocketOriginAndAuth:
    def test_cross_origin_rejected_with_1008(self):
        app = FastAPI()
        ui = RefastApp()

        @ui.page("/")
        def home(ctx):
            return Text("Hi")

        app.include_router(ui.router)
        client = TestClient(app)

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws", headers={"origin": "https://evil.example"}):
                pass
        assert exc_info.value.code == 1008

    def test_null_origin_rejected(self):
        app = FastAPI()
        ui = RefastApp()
        app.include_router(ui.router)
        client = TestClient(app)

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws", headers={"origin": "null"}):
                pass
        assert exc_info.value.code == 1008

    def test_same_origin_accepted(self):
        app = FastAPI()
        ui = RefastApp()
        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws", headers={"origin": "http://testserver"}) as ws:
            ws.send_json({"type": "ping", "ts": 1.5})
            assert ws.receive_json() == {"type": "pong", "ts": 1.5}

    def test_explicit_allowed_origins(self):
        app = FastAPI()
        ui = RefastApp(allowed_origins=["https://trusted.example"])
        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws", headers={"origin": "https://trusted.example"}) as ws:
            ws.send_json({"type": "ping", "ts": 2.0})
            assert ws.receive_json() == {"type": "pong", "ts": 2.0}

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws", headers={"origin": "http://testserver"}):
                pass
        assert exc_info.value.code == 1008

    def test_wildcard_allowed_origins(self):
        app = FastAPI()
        ui = RefastApp(allowed_origins=["*"])
        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws", headers={"origin": "https://any.example"}) as ws:
            ws.send_json({"type": "ping", "ts": 3.0})
            assert ws.receive_json() == {"type": "pong", "ts": 3.0}

    def test_ws_auth_hook_async_rejects_and_allows(self):
        async def auth_hook(websocket):
            return websocket.headers.get("x-token") == "secret"

        app = FastAPI()
        ui = RefastApp(ws_auth_hook=auth_hook)
        app.include_router(ui.router)
        client = TestClient(app)

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws", headers={"x-token": "wrong"}):
                pass
        assert exc_info.value.code == 1008

        with client.websocket_connect("/ws", headers={"x-token": "secret"}) as ws:
            ws.send_json({"type": "ping", "ts": 4.0})
            assert ws.receive_json() == {"type": "pong", "ts": 4.0}

    def test_ws_auth_hook_exception_closes_1008(self):
        def broken_hook(websocket):
            raise RuntimeError("auth backend down")

        app = FastAPI()
        ui = RefastApp(ws_auth_hook=broken_hook)
        app.include_router(ui.router)
        client = TestClient(app)

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws"):
                pass
        assert exc_info.value.code == 1008


# =============================================================================
# CRIT-02: Server-Pinned bound_args, allowed_props, Type Validation, Sync CB
# =============================================================================


class _SampleItem(BaseModel):
    name: str
    qty: int


class TestCrit02CallbackSecurity:
    def test_registered_callback_stored_and_accessible(self):
        ctx = Context()

        async def handler(ctx, item_id: int):
            pass

        async def err_handler(ctx, exc):
            pass

        cb = ctx.callback(handler, props=["email"], on_error=err_handler, item_id=42)
        assert ctx.get_callback(cb.id) is handler
        reg = ctx.get_registered_callback(cb.id)
        assert isinstance(reg, RegisteredCallback)
        assert reg.func is handler
        assert reg.bound_args == {"item_id": 42}
        assert reg.allowed_props == ["email"]
        assert reg.on_error is err_handler

    def test_client_cannot_tamper_server_pinned_bound_args(self):
        captured: list[tuple[int, str]] = []

        async def delete_item(ctx: Context, item_id: int, tenant_id: str):
            captured.append((item_id, tenant_id))
            await ctx.show_toast("deleted")

        app = FastAPI()
        ui = RefastApp()

        @ui.page("/")
        def home(ctx: Context):
            return Button(
                "Delete",
                on_click=ctx.callback(delete_item, item_id=42, tenant_id="org_a"),
            )

        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "store_init", "path": "/", "data": {}})
            render_msg = ws.receive_json()
            assert ws.receive_json()["type"] == "store_ready"
            cb_id = _extract_callback_ids(render_msg["component"])[0]

            # Attacker attempts to overwrite server-pinned bound_args via both data and eventData
            ws.send_json(
                {
                    "type": "callback",
                    "callbackId": cb_id,
                    "data": {"item_id": 1, "tenant_id": "org_b"},
                    "eventData": {"item_id": 999, "tenant_id": "org_evil"},
                }
            )
            toast = ws.receive_json()
            assert toast["type"] == "toast"
            assert captured == [(42, "org_a")]

    def test_allowed_props_filters_unrequested_client_keys_including_regex(self):
        received: list[dict] = []

        async def submit(ctx: Context, **kwargs):
            received.append(kwargs)
            await ctx.show_toast("ok")

        app = FastAPI()
        ui = RefastApp()

        @ui.page("/")
        def home(ctx: Context):
            return Button(
                "Submit",
                on_click=ctx.callback(
                    submit,
                    props=["email", r"input_\d+"],
                    role="viewer",
                ),
            )

        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "store_init", "path": "/", "data": {}})
            render_msg = ws.receive_json()
            assert ws.receive_json()["type"] == "store_ready"
            cb_id = _extract_callback_ids(render_msg["component"])[0]

            ws.send_json(
                {
                    "type": "callback",
                    "callbackId": cb_id,
                    "data": {
                        "email": "alice@example.com",
                        "input_1": "hello",
                        "is_admin": True,
                        "role": "superadmin",
                    },
                    "eventData": {},
                }
            )
            assert ws.receive_json()["type"] == "toast"
            assert received == [
                {"email": "alice@example.com", "input_1": "hello", "role": "viewer"}
            ]

    def test_primitive_generic_union_and_basemodel_validation(self):
        # Also include an unresolvable forward ref on one param to verify
        # per-parameter fallback under `from __future__ import annotations`
        # still validates primitives, generics, unions, and module-level BaseModels!
        def fn(
            ctx: UnresolvableForwardRef,  # noqa: F821
            count: int,
            flag: bool,
            tags: list[int],
            opt: int | None,
            item: _SampleItem,
        ):
            pass

        kwargs = _filter_callback_kwargs(
            fn,
            {},
            {
                "count": "5",
                "flag": True,
                "tags": [1, "2"],
                "opt": None,
                "item": {"name": "book", "qty": 3},
            },
        )
        assert kwargs["count"] == 5
        assert kwargs["flag"] is True
        assert kwargs["tags"] == [1, 2]
        assert kwargs["opt"] is None
        assert isinstance(kwargs["item"], _SampleItem)

        with pytest.raises(ValidationError):
            _filter_callback_kwargs(fn, {}, {"flag": "definitely-not-bool"})

        with pytest.raises(ValidationError):
            _filter_callback_kwargs(fn, {}, {"tags": ["not-an-int"]})

        with pytest.raises(ValidationError):
            _filter_callback_kwargs(fn, {}, {"item": {"name": "book", "qty": "bad"}})

    def test_sync_callback_executes_cleanly(self):
        called: list[int] = []

        def sync_handler(ctx: Context, count: int):
            called.append(count)

        app = FastAPI()
        ui = RefastApp()

        @ui.page("/")
        def home(ctx: Context):
            return Button("Sync", on_click=ctx.callback(sync_handler, count=7))

        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "store_init", "path": "/", "data": {}})
            render_msg = ws.receive_json()
            assert ws.receive_json()["type"] == "store_ready"
            cb_id = _extract_callback_ids(render_msg["component"])[0]

            ws.send_json({"type": "callback", "callbackId": cb_id, "data": {}, "eventData": {}})
            # Synchronize with a ping so the callback task has completed
            ws.send_json({"type": "ping", "ts": 1.0})
            assert ws.receive_json() == {"type": "pong", "ts": 1.0}
            # Give brief moment if thread is finishing
            assert called == [7]

    def test_error_handler_filters_ctx_and_exc_collision_keys(self):
        captured_errors: list[tuple[str, dict]] = []

        async def failing(ctx: Context, count: int):
            raise RuntimeError("boom")

        async def on_err(ctx: Context, exc: Exception, **kwargs):
            captured_errors.append((str(exc), kwargs))
            await ctx.show_toast("handled")

        # Direct unit test of helper
        filtered = _filter_error_handler_kwargs(
            on_err, {"ctx": "spoof", "exc": "spoof", "safe": 123}
        )
        assert filtered == {"safe": 123}

        app = FastAPI()
        ui = RefastApp()

        @ui.page("/")
        def home(ctx: Context):
            return Button(
                "Fail",
                on_click=ctx.callback(failing, on_error=on_err, count=1),
            )

        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "store_init", "path": "/", "data": {}})
            render_msg = ws.receive_json()
            assert ws.receive_json()["type"] == "store_ready"
            cb_id = _extract_callback_ids(render_msg["component"])[0]

            ws.send_json(
                {
                    "type": "callback",
                    "callbackId": cb_id,
                    "data": {"ctx": "injected", "exc": "injected", "extra": "ok"},
                    "eventData": {},
                }
            )
            toast = ws.receive_json()
            assert toast["type"] == "toast"
            assert toast["message"] == "handled"
            assert len(captured_errors) == 1
            assert captured_errors[0][0] == "boom"
            assert "ctx" not in captured_errors[0][1]
            assert "exc" not in captured_errors[0][1]
            assert captured_errors[0][1]["count"] == 1


# =============================================================================
# CRIT-03: Extension Path Traversal, Reflected XSS & Mutable Defaults
# =============================================================================


class TestCrit03Extensions:
    def test_extension_path_traversal_blocked(self, tmp_path: Path):
        static_dir = tmp_path / "static"
        static_dir.mkdir()
        (static_dir / "ok.js").write_text("console.log('ok');", encoding="utf-8")
        secret_file = tmp_path / "secret.txt"
        secret_file.write_text("TOP_SECRET", encoding="utf-8")

        class MyExt(Extension):
            name = "my-ext"
            scripts = ["ok.js"]

            @property
            def static_path(self) -> Path:
                return static_dir

        ext = MyExt()
        assert ext.get_static_file_path("ok.js") == (static_dir / "ok.js").resolve()

        # Traversal & malformed payloads must all return None
        for bad in [
            "",
            "/etc/passwd",
            "//etc/passwd",
            str(secret_file),
            "../secret.txt",
            "sub/../../secret.txt",
            "..\\secret.txt",
            "ok.js\x00.png",
        ]:
            assert ext.get_static_file_path(bad) is None, f"Failed to reject {bad!r}"

    def test_extension_404_returns_json_no_reflected_xss(self):
        app = FastAPI()
        ui = RefastApp(auto_discover_extensions=False)
        app.include_router(ui.router)
        client = TestClient(app)

        xss = "<script>alert(1)</script>"
        resp = client.get(f"/static/ext/{xss}/file.js")
        assert resp.status_code == 404
        assert "application/json" in resp.headers["content-type"]
        assert "<script>" not in resp.text

    def test_extension_mutable_list_defaults_isolated(self):
        class ExtA(Extension):
            name = "ext-a"

        class ExtB(Extension):
            name = "ext-b"

        a = ExtA()
        b = ExtB()
        a.scripts.append("a.js")
        a.styles.append("a.css")
        assert b.scripts == []
        assert b.styles == []
        assert Extension.scripts == ()
        assert Extension.styles == ()


# =============================================================================
# HIGH-01: WS Leaks, Size Limit, Malformed JSON, Concurrency, ContextVar, Refresh
# =============================================================================


class TestHigh01WebSocketRobustness:
    def test_ws_max_message_bytes_enforced(self):
        app = FastAPI()
        ui = RefastApp(max_ws_message_bytes=64)
        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws") as ws:
            ws.send_text(json.dumps({"type": "navigate", "path": "/" + "a" * 200}))
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
            assert exc_info.value.code == 1009

    def test_ws_malformed_json_does_not_crash_loop(self):
        app = FastAPI()
        ui = RefastApp()
        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws") as ws:
            ws.send_text("{not valid json")
            err = ws.receive_json()
            assert err["type"] == "validation_error"
            # Loop is still alive
            ws.send_json({"type": "ping", "ts": 99.0})
            assert ws.receive_json() == {"type": "pong", "ts": 99.0}

    def test_ws_context_cleaned_up_on_disconnect(self):
        app = FastAPI()
        ui = RefastApp()
        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "ping", "ts": 1.0})
            ws.receive_json()
            assert len(ui.active_contexts) == 1

        assert len(ui.active_contexts) == 0

    @pytest.mark.asyncio
    async def test_concurrent_callbacks_event_data_isolated(self):
        ctx = Context()
        seen: list[tuple[str, dict]] = []

        async def worker(name: str, payload: dict, delay: float):
            tok = ctx.set_event_data(payload)
            try:
                await asyncio.sleep(delay)
                seen.append((name, ctx.event_data))
            finally:
                ctx._reset_event_data(tok)

        await asyncio.gather(
            worker("t1", {"v": 1}, 0.03),
            worker("t2", {"v": 2}, 0.01),
        )
        assert ("t1", {"v": 1}) in seen
        assert ("t2", {"v": 2}) in seen

    @pytest.mark.asyncio
    async def test_ctx_load_and_refresh_clear_callbacks_and_await_async_page(self):
        ws = AsyncMock()
        ui = RefastApp()

        async def async_home(ctx: Context):
            return Button("New", id="btn", on_click=ctx.callback(lambda c: None))

        ui.page("/")(async_home)

        ctx = Context(websocket=ws, app=ui)
        stale_cb = ctx.callback(lambda c: None)
        assert ctx.get_callback(stale_cb.id) is not None

        # Full refresh clears stale callbacks and awaits async page
        await ctx.refresh()
        assert ctx.get_callback(stale_cb.id) is None
        assert len(ctx._callbacks) == 1
        assert ws.send_json.call_args[0][0]["type"] == "refresh"

        # Partial refresh preserves existing callbacks
        existing_id = next(iter(ctx._callbacks))
        await ctx.refresh(target_id="btn")
        assert ctx.get_callback(existing_id) is not None

        # ctx.load clears callbacks and awaits async page
        await ctx.load("/")
        assert ctx.get_callback(existing_id) is None
        assert len(ctx._callbacks) == 1

    def test_ws_callback_rate_limit_and_concurrency_bound(self):
        app = FastAPI()
        ui = RefastApp(max_concurrent_callbacks=1)
        ui._ws_rate_limit_burst = 2  # type: ignore[attr-defined]
        ui._ws_rate_limit_rate = 0.0  # type: ignore[attr-defined]

        async def fast_cb(ctx: Context):
            await ctx.show_toast("ok")

        @ui.page("/")
        def home(ctx: Context):
            return Button("Go", on_click=ctx.callback(fast_cb))

        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "store_init", "path": "/", "data": {}})
            render_msg = ws.receive_json()
            assert ws.receive_json()["type"] == "store_ready"
            cb_id = _extract_callback_ids(render_msg["component"])[0]

            # 1st and 2nd succeed; 3rd exceeds burst=2
            for _ in range(3):
                ws.send_json({"type": "callback", "callbackId": cb_id, "data": {}, "eventData": {}})

            responses = [ws.receive_json() for _ in range(3)]
            messages = [r["message"] for r in responses]
            assert messages.count("ok") == 2
            assert "Rate limit exceeded" in messages

    @pytest.mark.asyncio
    async def test_disconnected_ws_never_resurrected_in_contexts(self):
        ui = RefastApp()
        _ = ui.router
        ws = AsyncMock()
        ctx = Context(websocket=ws, app=ui)
        # Note: ws is NOT in ui._router._websocket_contexts (simulating disconnect)
        from refast.models.messages import PingMessage

        await ui._router._handle_websocket_message(ctx, ws, PingMessage(type="ping", ts=1.0))
        assert ws not in ui._router._websocket_contexts

    def test_callback_validation_error_toast_gated_by_debug(self):
        def make_client(debug: bool) -> TestClient:
            app = FastAPI()
            ui = RefastApp(debug=debug)

            async def typed_cb(ctx: Context, count: int):
                pass

            @ui.page("/")
            def home(ctx: Context):
                return Button("Go", on_click=ctx.callback(typed_cb))

            app.include_router(ui.router)
            return TestClient(app)

        for debug_flag in (False, True):
            client = make_client(debug_flag)
            with client.websocket_connect("/ws") as ws:
                ws.send_json({"type": "store_init", "path": "/", "data": {}})
                render_msg = ws.receive_json()
                assert ws.receive_json()["type"] == "store_ready"
                cb_id = _extract_callback_ids(render_msg["component"])[0]

                ws.send_json(
                    {
                        "type": "callback",
                        "callbackId": cb_id,
                        "data": {"count": "not-an-int"},
                        "eventData": {},
                    }
                )
                if debug_flag:
                    dbg = ws.receive_json()
                    assert dbg["type"] == "debug_event"
                toast = ws.receive_json()
                assert toast["type"] == "toast"
                assert toast["message"] == "Validation Error"
                if debug_flag:
                    assert "integer" in toast["description"].lower()
                else:
                    assert toast["description"] == "Invalid input provided."


# =============================================================================
# HIGH-02: Event Forgery & Channel Subscriptions
# =============================================================================


class TestHigh02EventSecurity:
    def test_client_cannot_forge_server_only_events(self):
        server_called = False
        client_called = False

        app = FastAPI()
        ui = RefastApp()

        @ui.on("internal:admin_reset")
        async def admin_reset(ctx, event):
            nonlocal server_called
            server_called = True

        @ui.on("ui:custom_ping", allow_client=True)
        async def custom_ping(ctx, event):
            nonlocal client_called
            client_called = True
            await ctx.show_toast("ponged")

        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws") as ws:
            # Forged server-only event is ignored
            ws.send_json({"type": "event", "eventType": "internal:admin_reset", "data": {}})
            # Allowed client event succeeds
            ws.send_json({"type": "event", "eventType": "ui:custom_ping", "data": {"a": 1}})
            resp = ws.receive_json()
            assert resp["type"] == "toast"
            assert resp["message"] == "ponged"

        assert server_called is False
        assert client_called is True

    def test_subscribe_and_unsubscribe_tracked_on_context(self):
        app = FastAPI()
        ui = RefastApp()
        app.include_router(ui.router)
        client = TestClient(app)

        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "subscribe", "channel": "room-1"})
            ws.send_json({"type": "ping", "ts": 1.0})
            ws.receive_json()
            assert "room-1" in ui.active_contexts[0]._channels

            ws.send_json({"type": "unsubscribe", "eventType": "room-1"})
            ws.send_json({"type": "ping", "ts": 2.0})
            ws.receive_json()
            assert "room-1" not in ui.active_contexts[0]._channels


# =============================================================================
# HIGH-04 & MED-01: Streaming Upload, Rollback, Quotas, Disk Sidecars, Headers
# =============================================================================


class TestHigh04UploadsAndFileStore:
    def test_upload_batch_rollback_on_oversized_second_file(self):
        store = MemoryFileStore(max_size_bytes=50)
        ui = RefastApp(file_store=store)
        app = FastAPI()
        app.include_router(ui.router)
        client = TestClient(app)

        resp = client.post(
            "/api/upload",
            files=[
                ("files", ("small.txt", b"hello", "text/plain")),
                ("files", ("huge.txt", b"x" * 200, "text/plain")),
            ],
        )
        assert resp.status_code == 413
        # First file must have been rolled back from store
        assert len(store._files) == 0

    @pytest.mark.asyncio
    async def test_memory_file_store_quotas_and_close(self):
        store = MemoryFileStore(max_size_bytes=100, max_total_bytes=15, max_files=2)
        f1 = await store.store_file(b"12345", "1.bin")
        f2 = await store.store_file(b"67890", "2.bin")
        # Adding a 3rd file evicts oldest (f1) due to max_files=2
        f3 = await store.store_file(b"abcde", "3.bin")
        assert await store.get_file(f1.id) is None
        assert await store.get_file(f2.id) == b"67890"
        assert await store.get_file(f3.id) == b"abcde"

        # Adding 12 bytes exceeds max_total_bytes=15 so f2 & f3 are evicted until it fits
        f4 = await store.store_file(b"x" * 12, "4.bin")
        assert await store.get_file(f4.id) == b"x" * 12
        assert len(store._files) == 1
        await store.close()

    @pytest.mark.asyncio
    async def test_disk_file_store_sidecar_multi_worker_and_quotas(self, tmp_path: Path):
        store1 = DiskFileStore(
            directory=str(tmp_path),
            max_size_bytes=100,
            max_total_bytes=20,
            max_files=2,
        )
        info = await store1.store_file(
            b"worker-data", "report.pdf", "application/pdf", inline=True
        )
        assert (tmp_path / f"{info.id}.meta.json").is_file()

        # Simulate a second worker / restart with empty in-memory _metadata
        store2 = DiskFileStore(directory=str(tmp_path))
        loaded_info = await store2.get_file_info(info.id)
        assert loaded_info is not None
        assert loaded_info.name == "report.pdf"
        assert loaded_info.inline is True
        assert await store2.get_file(info.id) == b"worker-data"

        # Quota eviction on store1 deletes both data and sidecar
        await store1.store_file(b"12345", "a.bin")
        await store1.store_file(b"67890", "b.bin")
        assert not (tmp_path / info.id).exists()
        assert not (tmp_path / f"{info.id}.meta.json").exists()

        await store1.close()
        await store2.close()

    @pytest.mark.asyncio
    async def test_file_handler_strips_crlf_and_sets_inline_sandbox_csp(self):
        store = MemoryFileStore()
        ui = RefastApp(file_store=store)
        app = FastAPI()
        app.include_router(ui.router)

        ctx = Context(app=ui)
        url = await ctx.create_file_url(
            b"<html>hi</html>",
            "evil\r\nX-Injected: yes.html",
            "text/html",
            inline=True,
        )
        att_url = await ctx.create_file_url(
            b"plain",
            "note\r\n.txt",
            "text/plain",
            inline=False,
        )

        client = TestClient(app)
        resp_inline = client.get(url)
        assert resp_inline.status_code == 200
        assert "\r" not in resp_inline.headers["content-disposition"]
        assert "\n" not in resp_inline.headers["content-disposition"]
        assert resp_inline.headers.get("content-security-policy") == "sandbox"

        resp_att = client.get(att_url)
        assert resp_att.status_code == 200
        assert "content-security-policy" not in resp_att.headers


# =============================================================================
# HIGH-08, MED-02, LOW-01: Theme Isolation, URL Sanitizer, JSON Safe, Misc
# =============================================================================


class TestMiscRemediation:
    @pytest.mark.asyncio
    async def test_set_theme_does_not_mutate_global_app_theme(self):
        original = Theme(font_family="Inter")
        new_theme = Theme(font_family="Roboto")
        ui = RefastApp(theme=original)
        ws = AsyncMock()
        ctx = Context(websocket=ws, app=ui)

        await ctx.set_theme(new_theme)
        assert ui.theme is original
        ws.send_json.assert_awaited_once()

    def test_sanitize_url_blocks_unsafe_schemes(self):
        assert sanitize_url("/dashboard") == "/dashboard"
        assert sanitize_url("https://example.com/a?b=1") == "https://example.com/a?b=1"
        assert sanitize_url("mailto:user@example.com") == "mailto:user@example.com"
        assert sanitize_url("tel:+123456") == "tel:+123456"

        for bad in [
            "",
            "   ",
            "javascript:alert(1)",
            "JAVASCRIPT:alert(1)",
            "java\tscript:alert(1)",
            "java\nscript:alert(1)",
            "vbscript:msgbox(1)",
            "data:text/html,<script>alert(1)</script>",
            "file:///etc/passwd",
            "/\\evil.com",
            "\\\\evil.com",
            "https://example.com/\r\nSet-Cookie: a=1",
        ]:
            assert sanitize_url(bad) is None, f"Expected None for {bad!r}"

        assert sanitize_url("//evil.com", allow_external=False) is None
        assert sanitize_url("https://evil.com", allow_external=False) is None
        assert sanitize_url("mailto:a@b.com", allow_mailto=False) is None
        assert sanitize_url("tel:123", allow_tel=False) is None

    @pytest.mark.asyncio
    async def test_redirect_and_trigger_download_reject_unsafe_urls(self):
        ws = AsyncMock()
        ctx = Context(websocket=ws)

        with pytest.raises(ValueError):
            await ctx.redirect("javascript:alert(1)")
        with pytest.raises(ValueError):
            await ctx.redirect("data:text/html,xss")
        with pytest.raises(ValueError):
            await ctx.trigger_download("javascript:alert(1)", "x.txt")
        with pytest.raises(ValueError):
            await ctx.trigger_download("vbscript:evil()", "x.txt")
        ws.send_json.assert_not_called()

        await ctx.redirect("/safe")
        await ctx.trigger_download("/api/file/123", "report.csv")
        assert ws.send_json.await_count == 2

    def test_sanitize_json_value_handles_non_finite_cycles_and_depth(self):
        shared = {"x": 1}
        cyclic: dict = {"a": float("nan"), "b": float("inf"), "c": float("-inf")}
        cyclic["self"] = cyclic
        cyclic["d"] = Decimal("NaN")
        cyclic["dag1"] = shared
        cyclic["dag2"] = shared

        cleaned = sanitize_json_value(cyclic)
        assert cleaned["a"] is None
        assert cleaned["b"] is None
        assert cleaned["c"] is None
        assert cleaned["d"] is None
        assert cleaned["self"] is None
        assert cleaned["dag1"] == {"x": 1}
        assert cleaned["dag2"] == {"x": 1}
        # Strict JSON serialization succeeds
        dumped = json.dumps(cleaned, allow_nan=False)
        assert "NaN" not in dumped and "Infinity" not in dumped

        # Depth guard
        deep: dict = {}
        cur = deep
        for _ in range(20):
            nxt: dict = {}
            cur["n"] = nxt
            cur = nxt
        truncated = sanitize_json_value(deep, max_depth=5)
        assert truncated["n"]["n"]["n"]["n"]["n"] is None

    def test_api_page_prefers_explicit_path_param_and_sanitizes_nan(self):
        app = FastAPI()
        ui = RefastApp()

        @ui.page("/target")
        def target(ctx: Context):
            return Container(id="t", style={"opacity": math.nan})

        @ui.page("/")
        def home(ctx: Context):
            return Text("home")

        app.include_router(ui.router)
        client = TestClient(app)

        resp = client.get(
            "/api/page?path=/target",
            headers={"referer": "http://testserver/"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["id"] == "t"

    def test_synthesized_ws_request_has_get_method_and_session_wired(self):
        session = Session()
        session.set("user", "alice")
        ws = MagicMock()
        ws.scope = {
            "type": "websocket",
            "headers": [],
            "path": "/ws",
            "query_string": b"",
            "state": {"session": session},
        }
        ws.state = SimpleNamespace(session=session)

        ctx = Context(websocket=ws)
        assert ctx.request is not None
        assert ctx.request.method == "GET"
        assert ctx.session is session
        assert ctx.session.get("user") == "alice"

    def test_route_float_regex_and_trailing_slash_normalization(self):
        ui = RefastApp()

        @ui.page("/users/")
        def users(ctx):
            return Text("users")

        @ui.page("/price/{amount:float}")
        def price(ctx):
            return Text("price")

        handler, _ = ui.match_route("/users")
        assert handler is users
        handler2, _ = ui.match_route("/users/")
        assert handler2 is users

        p_handler, params = ui.match_route("/price/19.99")
        assert p_handler is price
        assert params == {"amount": 19.99}

        p_int, params_int = ui.match_route("/price/42")
        assert p_int is price
        assert params_int == {"amount": 42.0}

        # Malformed floats must NOT match
        assert ui.match_route("/price/...") == (None, {})
        assert ui.match_route("/price/1.2.3") == (None, {})

    def test_extension_validation_warnings_logged_when_debug_false(self, caplog):
        class BrokenExt(Extension):
            name = "broken-ext"
            scripts = ["missing.js"]

        ui = RefastApp(debug=False, auto_discover_extensions=False)
        with caplog.at_level(logging.WARNING):
            ui.register_extension(BrokenExt())
        assert any("Extension validation warning" in r.message for r in caplog.records)

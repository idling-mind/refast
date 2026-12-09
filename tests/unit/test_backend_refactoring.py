"""Unit tests for backend refactorings (#4, #5, #6, #7, #8)."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.datastructures import Headers

from refast import RefastApp
from refast.components.base import Container, Text
from refast.components.shadcn.charts import (
    Area,
    AreaChart,
    Bar,
    BarChart,
    ChartComponent,
    ChartContainer,
    ChartLegend,
    ChartStyle,
    ChartTooltip,
    ChartTooltipContent,
    Line,
    LineChart,
    Pie,
    PieChart,
    Sankey,
    Scatter,
    ScatterChart,
    Treemap,
    XAxis,
)
from refast.context import Callback, Context
from refast.events.broadcast import BroadcastManager, BroadcastMessage, PubSubBackend
from refast.events.manager import EventManager
from refast.events.manager import _get_type_adapter as events_get_type_adapter
from refast.events.stream import EventStream, WebSocketConnection
from refast.events.types import Event
from refast.router import (
    _UNSAFE_CONTENT_TYPES,
    STATIC_DIR,
    _filter_callback_kwargs,
    _filter_error_handler_kwargs,
    _TokenBucket,
)
from refast.routing.callbacks import (
    _get_type_adapter as callbacks_get_type_adapter,
)
from refast.routing.callbacks import (
    _invoke_callback_callable,
    _invoke_error_handler,
    validate_with_cached_adapter,
)
from refast.routing.uploads import (
    UploadLimitError,
    build_content_disposition,
    read_upload_stream,
    rollback_uploaded_files,
    sanitize_upload_content_type,
    sanitize_upload_filename,
)
from refast.routing.websocket import (
    cancel_pending_tasks,
    check_websocket_handshake,
)
from refast.security import (
    SecurityMiddleware,
    normalize_host,
    normalize_origin,
    validate_websocket_origin,
)
from refast.theme import Theme, ThemeColors

# =============================================================================
# Refac #8: Shared WebSocket Origin Validator
# =============================================================================


class TestWebSocketOriginValidation:
    """Tests for refast.security.origin canonical helpers and cross-module parity."""

    @pytest.mark.parametrize(
        ("raw", "allow_slash", "expected"),
        [
            ("http://example.com", False, "http://example.com"),
            ("HTTP://EXAMPLE.COM:80", False, "http://example.com"),
            ("https://example.com:443", False, "https://example.com"),
            ("https://example.com:8443", False, "https://example.com:8443"),
            ("http://[::1]:8000", False, "http://[::1]:8000"),
            ("https://[::1]:443", False, "https://[::1]"),
            ("https://example.com/", True, "https://example.com"),
            ("https://example.com/", False, None),
            ("null", False, None),
            ("NULL", False, None),
            ("", False, None),
            ("   ", False, None),
            ("javascript:alert(1)", False, None),
            ("ws://example.com", False, None),
            ("https://example.com/path", True, None),
            ("https://example.com?q=1", False, None),
            ("https://example.com#frag", False, None),
            ("https://user:pass@example.com", False, None),
            ("https://example.com:999999", False, None),
            ("http://[::1", False, None),
        ],
    )
    def test_normalize_origin(self, raw: str, allow_slash: bool, expected: str | None) -> None:
        assert normalize_origin(raw, allow_trailing_slash=allow_slash) == expected

    def test_normalize_host_strips_default_ports_and_rejects_injection(self) -> None:
        assert normalize_host("Example.COM:80", "http") == "example.com"
        assert normalize_host("example.com:443", "https") == "example.com"
        assert normalize_host("example.com:8080", "http") == "example.com:8080"
        assert normalize_host("[::1]:8000", "http") == "[::1]:8000"
        assert normalize_host("evil.com/path", "https") is None
        assert normalize_host("user@evil.com", "https") is None
        assert normalize_host("example.com", "ftp") is None

    def test_validate_websocket_origin_same_origin_and_case_insensitive_headers(self) -> None:
        # Case-insensitive plain dict
        assert validate_websocket_origin(
            {"Origin": "http://app.local:8000", "Host": "app.local:8000"},
            scheme="ws",
        )
        # Starlette Headers
        starlette_headers = Headers(
            raw=[(b"origin", b"https://app.example.com:443"), (b"host", b"app.example.com")]
        )
        assert validate_websocket_origin(starlette_headers, scheme="wss")
        # Cross-origin rejected
        assert not validate_websocket_origin(
            {"Origin": "https://evil.example.com", "Host": "app.example.com"},
            scheme="wss",
        )
        # Scheme mismatch rejected when scheme is supplied
        assert not validate_websocket_origin(
            {"Origin": "http://app.example.com", "Host": "app.example.com"},
            scheme="wss",
        )
        # Missing host fails same-origin check
        assert not validate_websocket_origin({"Origin": "http://app.example.com"})
        # fallback_host accepted when Host header missing
        assert validate_websocket_origin(
            {"Origin": "http://app.example.com"},
            fallback_host="app.example.com",
            scheme="ws",
        )

    def test_validate_websocket_origin_allowlist_and_require_origin(self) -> None:
        assert validate_websocket_origin({}, require_origin=False) is True
        assert validate_websocket_origin({}, require_origin=True) is False
        # Wildcard overrides require_origin
        assert validate_websocket_origin({}, allowed_origins=["*"], require_origin=True) is True
        # Explicit allowlist strips trailing slash & default port
        assert (
            validate_websocket_origin(
                {"Origin": "https://trusted.example:443"},
                allowed_origins=["https://trusted.example/"],
            )
            is True
        )
        assert (
            validate_websocket_origin(
                {"Origin": "https://other.example"},
                allowed_origins=["https://trusted.example"],
            )
            is False
        )

    def test_parity_across_middleware_router_and_event_stream(self) -> None:
        """SecurityMiddleware, RefastRouter, and EventStream agree on all Origin cases."""
        cases = [
            ("http://example.com", "example.com", "ws", None, True),
            ("https://evil.com", "example.com", "ws", None, False),
            ("null", "example.com", "ws", None, False),
            ("https://example.com", "example.com", "wss", None, True),
            ("http://example.com", "example.com", "wss", None, False),
            ("https://trusted.io", "example.com", "wss", ["https://trusted.io/"], True),
            ("https://evil.io", "example.com", "wss", ["https://trusted.io"], False),
            ("https://anything.io", "example.com", "ws", ["*"], True),
        ]

        async def dummy_asgi(scope, receive, send):
            pass

        for origin, host, scheme, allowed, expected in cases:
            mw = SecurityMiddleware(
                dummy_asgi,
                secret_key="a-strong-secret-key-32-bytes-long!",
                allowed_origins=allowed,
            )
            scope = {
                "type": "websocket",
                "scheme": scheme,
                "headers": [
                    (b"origin", origin.encode()),
                    (b"host", host.encode()),
                ],
            }
            mw_result = mw._is_ws_origin_allowed(scope)

            app = RefastApp(allowed_origins=allowed)
            _ = app.router  # initialize RefastRouter
            ws = AsyncMock()
            ws.headers = Headers(scope=scope)
            ws.scope = scope
            ws.url = AsyncMock()
            ws.url.netloc = host

            router_result = app._router._is_origin_allowed(ws)  # type: ignore[union-attr]
            stream_result = app.event_stream._is_origin_allowed(ws)

            assert mw_result is expected, f"Middleware mismatch for {origin=} {host=} {allowed=}"
            assert router_result is expected, f"Router mismatch for {origin=} {host=} {allowed=}"
            assert stream_result is expected, (
                f"EventStream mismatch for {origin=} {host=} {allowed=}"
            )


# =============================================================================
# Refac #7: Cached Pydantic TypeAdapter Validation
# =============================================================================


class TestCachedTypeAdapter:
    """Tests for LRU-cached TypeAdapter validation in callbacks and EventManager."""

    def test_callback_type_adapter_cache_hits(self) -> None:
        callbacks_get_type_adapter.cache_clear()

        def handler(ctx: Context, ids: list[int], count: int) -> None:
            pass

        for i in range(5):
            kwargs = _filter_callback_kwargs(handler, {}, {"ids": [1, 2, i], "count": str(i)})
            assert kwargs == {"ids": [1, 2, i], "count": i}

        info = callbacks_get_type_adapter.cache_info()
        # 2 unique annotations (list[int], int) -> 2 misses, 8 hits across 5 invocations
        assert info.misses == 2
        assert info.hits == 8

    def test_callback_unhashable_annotation_fallback(self) -> None:
        unhashable_ann = Annotated[int, {"non_hashable_meta": [1, 2]}]
        assert validate_with_cached_adapter(unhashable_ann, "42") == 42
        with pytest.raises(ValidationError):
            validate_with_cached_adapter(unhashable_ann, "not-an-int")

    @pytest.mark.asyncio
    async def test_event_manager_caches_type_adapter_and_handles_unhashable(self) -> None:
        events_get_type_adapter.cache_clear()
        manager = EventManager()
        received: list[Any] = []

        @manager.on("numbers")
        async def on_numbers(ctx: Context | None, event: Event[list[int]]) -> None:
            received.append(event.data)

        for i in range(4):
            await manager.emit("numbers", [str(i), str(i + 1)])  # type: ignore[arg-type]

        assert received == [[0, 1], [1, 2], [2, 3], [3, 4]]
        info = events_get_type_adapter.cache_info()
        assert info.misses == 1
        assert info.hits == 3

        # Unhashable payload annotation fallback in EventManager
        unhashable_payload = Annotated[list[int], {"meta": "unhashable"}]

        async def on_unhashable(ctx: Context | None, event: Any) -> None:
            received.append(event.data)

        on_unhashable.__annotations__["event"] = Event[unhashable_payload]
        manager.register_handler("unhashable", on_unhashable)
        await manager.emit("unhashable", ["7", "8"])  # type: ignore[arg-type]
        assert received[-1] == [7, 8]


# =============================================================================
# Refac #6: Routing Decomposition & Backward-Compatible Re-exports
# =============================================================================


class TestRoutingDecomposition:
    """Tests for refast.routing.{callbacks,uploads,websocket} helpers and re-exports."""

    def test_router_backward_compatible_reexports(self) -> None:
        assert STATIC_DIR is not None
        assert callable(_filter_callback_kwargs)
        assert callable(_filter_error_handler_kwargs)
        assert "text/html" in _UNSAFE_CONTENT_TYPES
        bucket = _TokenBucket(capacity=2, refill_rate=1.0)
        assert bucket.consume() is True
        assert bucket.consume() is True
        assert bucket.consume() is False

    @pytest.mark.asyncio
    async def test_callback_callable_and_error_handler_helpers(self) -> None:
        calls: list[Any] = []

        def sync_fn(x: int) -> int:
            calls.append(("sync", x))
            return x * 2

        async def async_fn(x: int) -> int:
            calls.append(("async", x))
            return x * 3

        assert await _invoke_callback_callable(sync_fn, 5) == 10
        assert await _invoke_callback_callable(async_fn, 5) == 15

        captured: dict[str, Any] = {}

        async def on_err(ctx: Context, exc: Exception, item_id: int = 0) -> None:
            captured["ctx"] = ctx
            captured["exc"] = exc
            captured["item_id"] = item_id

        ctx = Context()
        err = ValueError("boom")
        await _invoke_error_handler(
            on_err,
            ctx,
            err,
            event_data_raw={"ctx": "spoofed", "exc": "spoofed"},
            callback_data={"item_id": 999, "blocked": "nope"},
            bound_args={"item_id": 42},
            allowed_props=["item_id"],
        )
        assert captured["ctx"] is ctx
        assert captured["exc"] is err
        assert captured["item_id"] == 42  # server-pinned bound_arg wins

    def test_upload_sanitization_and_content_disposition(self) -> None:
        assert sanitize_upload_filename("../../etc/passwd") == "passwd"
        assert sanitize_upload_filename("report\r\n.pdf") == "report.pdf"
        assert sanitize_upload_filename("...") == "upload"
        assert sanitize_upload_filename(None) == "upload"

        assert (
            sanitize_upload_content_type("text/html; charset=utf-8") == "application/octet-stream"
        )
        assert sanitize_upload_content_type("image/svg+xml") == "application/octet-stream"
        assert sanitize_upload_content_type("image/png") == "image/png"

        cd = build_content_disposition("my file\r\n.txt", inline=False)
        assert "\r" not in cd and "\n" not in cd
        assert cd.startswith('attachment; filename="my file.txt"; filename*=UTF-8\'\'')

        cd_inline = build_content_disposition("chart.png", inline=True)
        assert cd_inline.startswith('inline; filename="chart.png"')

    @pytest.mark.asyncio
    async def test_read_upload_stream_and_rollback(self) -> None:
        class FakeUpload:
            def __init__(self, chunks: list[bytes]) -> None:
                self._chunks = list(chunks)

            async def read(self, _size: int) -> bytes:
                return self._chunks.pop(0) if self._chunks else b""

        data, total = await read_upload_stream(
            FakeUpload([b"abc", b"def"]),  # type: ignore[arg-type]
            filename="ok.txt",
            per_file_limit=10,
            max_total=20,
            current_total=4,
        )
        assert data == b"abcdef"
        assert total == 10

        with pytest.raises(UploadLimitError) as exc_info:
            await read_upload_stream(
                FakeUpload([b"123456", b"789"]),  # type: ignore[arg-type]
                filename="big.bin",
                per_file_limit=5,
                max_total=100,
                current_total=0,
            )
        assert exc_info.value.filename == "big.bin"

        deleted: list[str] = []
        fake_store = AsyncMock()
        fake_store.delete_file.side_effect = lambda fid: deleted.append(fid)
        await rollback_uploaded_files(fake_store, ["id-1", "id-2"])
        assert deleted == ["id-1", "id-2"]

    @pytest.mark.asyncio
    async def test_websocket_handshake_and_task_cancellation(self) -> None:
        app = RefastApp(ws_auth_hook=lambda _ws: False)
        ws = AsyncMock()
        ws.headers = {"origin": "http://testserver", "host": "testserver"}
        ws.scope = {"scheme": "ws"}
        ws.url = AsyncMock()
        ws.url.netloc = "testserver"

        assert await check_websocket_handshake(ws, app) is False
        ws.close.assert_awaited_once_with(code=1008)

        # cancel_pending_tasks cancels and clears tracked tasks
        cancelled = False

        async def sleeper() -> None:
            nonlocal cancelled
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                cancelled = True
                raise

        task = asyncio.create_task(sleeper())
        await asyncio.sleep(0)
        pending = {task}
        await cancel_pending_tasks(pending)
        assert cancelled is True
        assert len(pending) == 0


# =============================================================================
# Refac #4: Unify RefastRouter WebSocket Tracking with EventStream & BroadcastManager
# =============================================================================


class _InMemoryPubSub:
    """In-memory PubSubBackend for testing cross-worker fanout."""

    def __init__(self) -> None:
        self.published: list[BroadcastMessage] = []
        self.handler = None
        self.closed = False

    async def publish(self, message: BroadcastMessage) -> None:
        self.published.append(message)

    async def subscribe(self, handler) -> None:
        self.handler = handler

    async def close(self) -> None:
        self.closed = True


class TestEventStreamBroadcastUnification:
    """Tests for RefastApp.event_stream / broadcaster unified with RefastRouter & Context."""

    def test_app_initializes_event_stream_and_broadcaster(self) -> None:
        pubsub = _InMemoryPubSub()
        assert isinstance(pubsub, PubSubBackend)
        app = RefastApp(allowed_origins=["https://app.example.com"], pubsub=pubsub)

        assert isinstance(app.event_stream, EventStream)
        assert isinstance(app.broadcaster, BroadcastManager)
        assert app.broadcaster.stream is app.event_stream
        assert app.broadcaster.pubsub is pubsub
        assert app.event_stream.allowed_origins == ["https://app.example.com"]

    def test_websocket_lifecycle_registers_in_event_stream_and_syncs_subscriptions(self) -> None:
        ui = RefastApp()

        @ui.page("/")
        def home(ctx: Context):
            return Container(Text("Hello"))

        api = FastAPI()
        api.include_router(ui.router)
        client = TestClient(api)

        assert ui.event_stream.connection_count == 0

        with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}) as ws:
            assert ui.event_stream.connection_count == 1
            assert len(ui.active_contexts) == 1
            ctx = ui.active_contexts[0]
            assert ctx.connection is not None
            assert ui.event_stream.get_connection(ctx.connection.id) is ctx.connection

            # Subscribe syncs BOTH WebSocketConnection.subscriptions and ctx._channels
            ws.send_json({"type": "subscribe", "channel": "room:42"})
            ws.send_json({"type": "ping", "ts": 1})
            assert ws.receive_json()["type"] == "pong"

            assert ctx.connection.is_subscribed("room:42")
            assert "room:42" in ctx._channels

            # Unsubscribe removes from BOTH
            ws.send_json({"type": "unsubscribe", "channel": "room:42"})
            ws.send_json({"type": "ping", "ts": 2})
            assert ws.receive_json()["type"] == "pong"

            assert not ctx.connection.is_subscribed("room:42")
            assert "room:42" not in ctx._channels

        # Disconnecting evicts from BOTH EventStream and _websocket_contexts
        assert ui.event_stream.connection_count == 0
        assert ui.active_contexts == []

    @pytest.mark.asyncio
    async def test_ctx_broadcast_and_broadcast_theme_use_broadcaster_and_pubsub(self) -> None:
        pubsub = _InMemoryPubSub()
        app = RefastApp(pubsub=pubsub)

        ws1 = AsyncMock()
        ws2 = AsyncMock()
        conn1 = WebSocketConnection(websocket=ws1, connected=True)
        conn2 = WebSocketConnection(websocket=ws2, connected=True)
        app.event_stream._connections[conn1.id] = conn1
        app.event_stream._connections[conn2.id] = conn2

        ctx1 = Context(websocket=ws1, app=app, connection=conn1)

        # ctx.broadcast excludes sender (ws1), delivers to ws2, and publishes raw payload to PubSub
        sent = await ctx1.broadcast("chat:new", {"text": "hello"})
        assert sent == 1
        ws1.send_json.assert_not_awaited()
        ws2.send_json.assert_awaited_once_with(
            {"type": "event", "eventType": "chat:new", "data": {"text": "hello"}}
        )
        assert len(pubsub.published) == 1
        pub_msg = pubsub.published[0]
        assert pub_msg.raw_payload is True
        assert pub_msg.event_type == "chat:new"
        assert pub_msg.data == {"type": "event", "eventType": "chat:new", "data": {"text": "hello"}}

        # ctx.broadcast_theme delivers to ALL local connections (ws1 + ws2) and publishes to PubSub
        ws2.send_json.reset_mock()
        theme = Theme(light=ThemeColors(primary="10 20% 30%"))
        theme_sent = await ctx1.broadcast_theme(theme)
        assert theme_sent == 2
        assert ws1.send_json.await_count == 1
        assert ws2.send_json.await_count == 1
        assert ws1.send_json.call_args[0][0]["type"] == "theme_update"
        assert len(pubsub.published) == 2
        assert pubsub.published[1].raw_payload is True
        assert pubsub.published[1].data["type"] == "theme_update"

        # Peer worker receives raw_payload via PubSub without echo loop
        peer_pubsub = _InMemoryPubSub()
        peer_app = RefastApp(pubsub=peer_pubsub)
        peer_ws = AsyncMock()
        peer_conn = WebSocketConnection(websocket=peer_ws, connected=True)
        peer_app.event_stream._connections[peer_conn.id] = peer_conn

        await peer_app.broadcaster.start()
        try:
            assert peer_pubsub.handler is not None
            await peer_pubsub.handler(pubsub.published[0])
            peer_ws.send_json.assert_awaited_once_with(
                {"type": "event", "eventType": "chat:new", "data": {"text": "hello"}}
            )
            assert peer_pubsub.published == []  # No echo loop
        finally:
            await peer_app.broadcaster.stop()


# =============================================================================
# Refac #5: Shared ChartComponent Base Helper
# =============================================================================


class TestChartComponentBase:
    """Tests for ChartComponent._render_chart shared base behavior."""

    def test_chart_classes_inherit_from_chart_component(self) -> None:
        classes = [
            ChartStyle,
            ChartContainer,
            ChartTooltip,
            ChartTooltipContent,
            ChartLegend,
            AreaChart,
            Area,
            BarChart,
            Bar,
            LineChart,
            Line,
            PieChart,
            Pie,
            ScatterChart,
            Scatter,
            Sankey,
            Treemap,
            XAxis,
        ]
        for cls in classes:
            assert issubclass(cls, ChartComponent), f"{cls.__name__} must subclass ChartComponent"

    def test_render_chart_filters_none_keeps_falsy_and_serializes_actions(self) -> None:
        cb = Callback(id="cb-1", func=lambda ctx: None)
        chart = AreaChart(
            data=[{"x": 1, "y": 2}],
            on_click=cb,
            class_name="custom-area",
            style={"opacity": 0.8},
            extra_props={"data_test": "yes"},
            children=[Area(data_key="y", hide=False, animation_begin=0)],
        )
        rendered = chart.render()
        props = rendered["props"]

        # None props are omitted
        assert "syncId" not in props
        assert "on_mouse_enter" not in props
        # Non-None props & actions are serialized
        assert props["on_click"] == cb.serialize()
        assert props["class_name"] == "custom-area"
        assert props["style"] == {"opacity": 0.8}
        assert props["data_test"] == "yes"
        # Children rendered
        assert len(rendered["children"]) == 1
        area_rendered = rendered["children"][0]
        assert "children" not in area_rendered
        # Falsy non-None values preserved
        assert area_rendered["props"]["hide"] is False
        assert area_rendered["props"]["animationBegin"] == 0
        assert "stack_id" not in area_rendered["props"]

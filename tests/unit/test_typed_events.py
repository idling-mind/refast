"""Tests for typed event handlers and callbacks."""

import pytest
from pydantic import BaseModel, ValidationError

from refast.app import RefastApp
from refast.events.types import Event
from refast.router import _filter_callback_kwargs


class UserLoginPayload(BaseModel):
    user_id: int
    session_token: str


class SearchPayload(BaseModel):
    query: str
    limit: int = 10


class TestTypedEvents:
    """Tests for strongly typed events using Pydantic."""

    @pytest.mark.asyncio
    async def test_typed_event_handler_success(self):
        """Test event handler with typed Event payload resolves correctly."""
        app = RefastApp()
        received_event = None

        @app.on("user:login")
        async def handle_login(ctx, event: Event[UserLoginPayload]):
            nonlocal received_event
            received_event = event

        # Emit event with valid dict payload
        await app.events.emit(
            "user:login",
            {"user_id": 123, "session_token": "secret_token"},
        )

        assert received_event is not None
        assert isinstance(received_event.data, UserLoginPayload)
        assert received_event.data.user_id == 123
        assert received_event.data.session_token == "secret_token"

    @pytest.mark.asyncio
    async def test_typed_event_handler_validation_error(self):
        """Test event handler raises ValidationError when input payload is invalid."""
        app = RefastApp()

        @app.on("user:login")
        async def handle_login(ctx, event: Event[UserLoginPayload]):
            pass

        # Emit event with missing fields (should raise ValidationError)
        with pytest.raises(ValidationError) as exc_info:
            await app.events.emit("user:login", {"user_id": 123})

        assert "session_token" in str(exc_info.value)

    def test_typed_callback_kwargs_success(self):
        """Test callback parameter validation with valid dictionary."""

        async def callback(ctx, payload: SearchPayload):
            pass

        event_data = {"query": "refast", "limit": 5}
        callback_data = {}

        kwargs = _filter_callback_kwargs(callback, event_data, callback_data)

        assert "payload" in kwargs
        assert isinstance(kwargs["payload"], SearchPayload)
        assert kwargs["payload"].query == "refast"
        assert kwargs["payload"].limit == 5

    def test_typed_callback_kwargs_defaults(self):
        """Test callback parameter validation uses model defaults."""

        async def callback(ctx, payload: SearchPayload):
            pass

        event_data = {"query": "refast"}
        callback_data = {}

        kwargs = _filter_callback_kwargs(callback, event_data, callback_data)

        assert "payload" in kwargs
        assert isinstance(kwargs["payload"], SearchPayload)
        assert kwargs["payload"].query == "refast"
        assert kwargs["payload"].limit == 10  # default value

    def test_typed_callback_kwargs_invalid(self):
        """Test callback parameter validation raises ValidationError for invalid input."""

        async def callback(ctx, payload: SearchPayload):
            pass

        # query is missing
        event_data = {"limit": 5}
        callback_data = {}

        with pytest.raises(ValidationError):
            _filter_callback_kwargs(callback, event_data, callback_data)

    def test_app_event_handlers_compat_property(self):
        """Test RefastApp._event_handlers backward compatibility property."""
        app = RefastApp()

        @app.on_event("test:compat")
        async def handler(ctx, event):
            pass

        assert "test:compat" in app._event_handlers
        assert app._event_handlers["test:compat"] == handler

    def test_websocket_callback_validation_error(self):
        """Test that validation error in callback over WebSocket returns a structured toast
        notification."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from refast.components import Button
        from refast.context import Context

        ui = RefastApp()

        async def search_callback(ctx: Context, payload: SearchPayload):
            pass

        @ui.page("/")
        def home(ctx: Context):
            return Button("Search", on_click=ctx.callback(search_callback))

        app = FastAPI()
        app.include_router(ui.router)
        client = TestClient(app)

        # Connect and get page html (to set up context session/callbacks)
        resp = client.get("/")
        assert resp.status_code == 200

        with client.websocket_connect("/ws") as ws:
            # First send store_init to initialize the page session & callbacks
            ws.send_json(
                {
                    "type": "store_init",
                    "data": {},
                    "path": "/",
                }
            )
            # Read store_ready and page_render response
            ws.receive_json()  # page_render
            ws.receive_json()  # store_ready

            # Retrieve registered callback ID from Context
            contexts = ui._router.active_contexts
            assert len(contexts) == 1
            ctx = contexts[0]
            callback_id = list(ctx._callbacks.keys())[0]

            # Send callback trigger message with INVALID data (missing 'query')
            ws.send_json(
                {
                    "type": "callback",
                    "callbackId": callback_id,
                    "data": {},
                    "eventData": {"limit": 5},
                }
            )

            # Receive the response — in production (debug=False), should be a generic toast
            response = ws.receive_json()
            assert response["type"] == "toast"
            assert "Validation Error" in response["message"]
            assert response["description"] == "Invalid input provided."

    @pytest.mark.asyncio
    async def test_custom_callback_on_error_handler(self):
        """Test that custom callback error handler is invoked with (ctx, exc, **combined) when
        validation fails."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from refast.components import Button
        from refast.context import Context

        ui = RefastApp()
        error_called_with = None

        async def error_handler(ctx: Context, error: Exception, **kwargs):
            nonlocal error_called_with
            error_called_with = (error, kwargs)
            ctx.state["query_result"] = "Error handled!"
            await ctx.show_toast("Error Handled Customly", variant="success")

        async def search_callback(ctx: Context, payload: SearchPayload):
            pass

        @ui.page("/")
        def home(ctx: Context):
            return Button("Search", on_click=ctx.callback(search_callback, on_error=error_handler))

        app = FastAPI()
        app.include_router(ui.router)
        client = TestClient(app)

        resp = client.get("/")
        assert resp.status_code == 200

        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "store_init", "data": {}, "path": "/"})
            ws.receive_json()  # page_render
            ws.receive_json()  # store_ready

            contexts = ui._router.active_contexts
            assert len(contexts) == 1
            ctx = contexts[0]
            callback_id = list(ctx._callbacks.keys())[0]

            # Trigger callback with invalid data (missing query)
            ws.send_json(
                {
                    "type": "callback",
                    "callbackId": callback_id,
                    "data": {"custom_arg": "value"},
                    "eventData": {"limit": 5},
                }
            )

            # Receive the custom success toast from the error handler
            # (instead of default validation error)
            response = ws.receive_json()
            assert response["type"] == "toast"
            assert response["message"] == "Error Handled Customly"

            # Check that state was updated
            assert ctx.state["query_result"] == "Error handled!"
            assert error_called_with is not None
            assert isinstance(error_called_with[0], ValidationError)
            # kwargs should have raw merged eventData and callback data
            assert error_called_with[1] == {"limit": 5, "custom_arg": "value"}

    @pytest.mark.asyncio
    async def test_custom_event_on_error_handler(self):
        """Test that custom event error handler is invoked with when validation fails."""
        from refast.context import Context

        ui = RefastApp()
        error_called_with = None

        async def error_handler(ctx: Context, error: Exception, **kwargs):
            nonlocal error_called_with
            error_called_with = (error, kwargs)

        @ui.on("search:query_event", on_error=error_handler)
        async def handle_search_event(ctx: Context, event: Event[SearchPayload]):
            pass

        # Emit invalid payload
        invalid_data = {"limit": 5}
        # Since emit runs on the server directly, we check that emit invokes the error handler
        # and doesn't propagate ValidationError
        await ui.events.emit("search:query_event", invalid_data, ctx=None)

        assert error_called_with is not None
        assert isinstance(error_called_with[0], ValidationError)
        assert "event" in error_called_with[1]
        assert error_called_with[1]["event"].data == invalid_data


class TestEventManagerHardening:
    """Tests for EventManager allow_client, sync handlers, and annotation resolution."""

    @pytest.mark.asyncio
    async def test_emit_client_blocks_server_only_handlers(self):
        """emit_client / from_client=True must NOT invoke handlers without allow_client=True."""
        from refast.events.manager import EventManager

        manager = EventManager()
        server_called = []
        client_called = []

        @manager.on("admin:delete")
        async def server_handler(ctx, event):
            server_called.append(event.data)

        @manager.on("chat:send", allow_client=True)
        async def client_handler(ctx, event):
            client_called.append(event.data)

        # Client attempt to forge server-only event is rejected
        res = await manager.emit_client("admin:delete", {"target": "all"})
        assert res == []
        assert server_called == []

        # emit(..., from_client=True) also enforces allow_client
        res2 = await manager.emit("admin:delete", {"target": "all"}, from_client=True)
        assert res2 == []
        assert server_called == []

        # Client-allowed event succeeds via emit_client
        await manager.emit_client("chat:send", {"text": "hi"})
        assert client_called == [{"text": "hi"}]

        # Server emit() invokes server-only handlers normally
        await manager.emit("admin:delete", {"target": "one"})
        assert server_called == [{"target": "one"}]

    @pytest.mark.asyncio
    async def test_emit_client_filters_mixed_handlers_on_same_event(self):
        """emit_client runs only allow_client=True handlers when mixed on one event."""
        from refast.events.manager import EventManager

        manager = EventManager()
        invoked = []

        @manager.on("shared:event")
        async def internal_only(ctx, event):
            invoked.append("internal")

        @manager.on("shared:event", allow_client=True)
        async def public_handler(ctx, event):
            invoked.append("public")

        await manager.emit_client("shared:event", {})
        assert invoked == ["public"]

        invoked.clear()
        await manager.emit("shared:event", {})
        assert invoked == ["internal", "public"]

    @pytest.mark.asyncio
    async def test_sync_event_handler_and_sync_error_handler(self):
        """Sync def handlers and sync on_error handlers execute cleanly without TypeError."""
        from refast.events.manager import EventManager

        manager = EventManager()
        side_effects = []
        errors = []

        def sync_handler(ctx, event: Event[SearchPayload]):
            side_effects.append(event.data.query)
            return event.data.limit * 2

        def sync_error_handler(ctx, exc, event=None):
            errors.append((type(exc), event.type))
            return "recovered"

        manager.register_handler(
            "sync:search",
            sync_handler,
            on_error=sync_error_handler,
            allow_client=True,
        )

        results = await manager.emit_client("sync:search", {"query": "hello", "limit": 7})
        assert results == [14]
        assert side_effects == ["hello"]

        # Validation failure invokes sync error handler cleanly
        err_results = await manager.emit_client("sync:search", {"limit": 7})
        assert err_results == ["recovered"]
        assert errors == [(ValidationError, "sync:search")]

    def test_get_handler_payload_model_variants(self):
        """get_handler_event_payload_model supports Optional, Union, and Annotated."""
        from typing import Annotated, Optional

        from refast.events.manager import get_handler_event_payload_model

        def opt_handler(ctx, event: Optional[Event[SearchPayload]]):  # noqa: UP045
            pass

        def pipe_handler(ctx, event: Event[SearchPayload] | None):
            pass

        def ann_outer_handler(ctx, event: Annotated[Event[SearchPayload], "meta"]):
            pass

        def ann_inner_handler(ctx, event: Event[Annotated[SearchPayload, "meta"]]):
            pass

        assert get_handler_event_payload_model(opt_handler) is SearchPayload
        assert get_handler_event_payload_model(pipe_handler) is SearchPayload
        assert get_handler_event_payload_model(ann_outer_handler) is SearchPayload
        assert get_handler_event_payload_model(ann_inner_handler) is SearchPayload

    @pytest.mark.asyncio
    async def test_future_annotations_with_unresolvable_ctx_type(self):
        """from __future__ import annotations works even when another parameter is unresolvable."""
        from refast.events.manager import EventManager, get_handler_event_payload_model

        ns: dict = {
            "Event": Event,
            "UserLoginPayload": UserLoginPayload,
        }
        code = (
            "from __future__ import annotations\n"
            "from typing import Annotated, Optional\n"
            "async def handler(\n"
            "    ctx: UnresolvableContext,\n"
            "    event: Optional[Annotated[Event[UserLoginPayload], 'tag']],\n"
            "):\n"
            "    return event.data.user_id\n"
        )
        exec(compile(code, "<future_test>", "exec"), ns)
        handler = ns["handler"]

        assert get_handler_event_payload_model(handler) is UserLoginPayload

        manager = EventManager()
        manager.register_handler("future:login", handler)
        res = await manager.emit("future:login", {"user_id": 99, "session_token": "tok"})
        assert res == [99]

        with pytest.raises(ValidationError):
            await manager.emit("future:login", {"user_id": 99})

    @pytest.mark.asyncio
    async def test_typeadapter_validates_non_basemodel_event_payload(self):
        """Event[dict[str, int]] and Event[list[int]] validate via Pydantic TypeAdapter."""
        from refast.events.manager import EventManager

        manager = EventManager()

        @manager.on("metrics:batch")
        async def handle_metrics(ctx, event: Event[dict[str, int]]):
            return sum(event.data.values())

        res = await manager.emit("metrics:batch", {"a": "10", "b": 20})
        assert res == [30]

        with pytest.raises(ValidationError):
            await manager.emit("metrics:batch", {"a": "not-an-int"})


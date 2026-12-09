"""Tests for WebSocket message validation using Pydantic."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from refast import RefastApp
from refast.components import Button
from refast.models.messages import (
    CallbackMessage,
    EventMessage,
    NavigateMessage,
    PingMessage,
    StoreInitMessage,
    StoreSyncMessage,
    SubscribeMessage,
    UnsubscribeMessage,
    client_message_adapter,
)


def test_valid_callback_message():
    """Test parsing a valid callback message."""
    data = {
        "type": "callback",
        "callbackId": "test-id-123",
        "data": {"foo": "bar"},
        "eventData": {"value": "hello"},
    }
    msg = client_message_adapter.validate_python(data)
    assert isinstance(msg, CallbackMessage)
    assert msg.type == "callback"
    assert msg.callback_id == "test-id-123"
    assert msg.data == {"foo": "bar"}
    assert msg.event_data == {"value": "hello"}


def test_valid_store_init_message():
    """Test parsing a valid store_init message with nested store namespaces."""
    data = {
        "type": "store_init",
        "data": {"local": {"theme": "dark"}, "session": {"step": "1"}},
        "path": "/dashboard",
    }
    msg = client_message_adapter.validate_python(data)
    assert isinstance(msg, StoreInitMessage)
    assert msg.type == "store_init"
    assert msg.data == {"local": {"theme": "dark"}, "session": {"step": "1"}}
    assert msg.path == "/dashboard"


def test_invalid_store_init_flat_data_rejected():
    """Test that non-dict namespace entries in store_init are rejected."""
    data = {
        "type": "store_init",
        "data": {"session_var": "val"},
        "path": "/dashboard",
    }
    with pytest.raises(ValidationError):
        client_message_adapter.validate_python(data)


def test_valid_navigate_message():
    """Test parsing a valid navigate message."""
    data = {
        "type": "navigate",
        "path": "/profile",
    }
    msg = client_message_adapter.validate_python(data)
    assert isinstance(msg, NavigateMessage)
    assert msg.type == "navigate"
    assert msg.path == "/profile"


def test_valid_event_message():
    """Test parsing a valid event message."""
    data = {
        "type": "event",
        "eventType": "custom_click",
        "data": {"x": 10},
    }
    msg = client_message_adapter.validate_python(data)
    assert isinstance(msg, EventMessage)
    assert msg.type == "event"
    assert msg.event_type == "custom_click"
    assert msg.data == {"x": 10}


def test_valid_store_sync_message():
    """Test parsing a valid store_sync message with nested store namespaces."""
    data = {
        "type": "store_sync",
        "data": {"local": {"a": "1"}, "session": {}},
    }
    msg = client_message_adapter.validate_python(data)
    assert isinstance(msg, StoreSyncMessage)
    assert msg.type == "store_sync"
    assert msg.data == {"local": {"a": "1"}, "session": {}}


def test_invalid_store_sync_flat_data_rejected():
    """Test that non-dict namespace entries in store_sync are rejected."""
    data = {
        "type": "store_sync",
        "data": {"a": 1},
    }
    with pytest.raises(ValidationError):
        client_message_adapter.validate_python(data)


def test_invalid_callback_non_dict_event_data_rejected():
    """Test that non-dict eventData in callback messages is rejected."""
    for bad_event_data in ("string", [1, 2, 3], 42):
        with pytest.raises(ValidationError):
            client_message_adapter.validate_python(
                {
                    "type": "callback",
                    "callbackId": "cb-1",
                    "data": {},
                    "eventData": bad_event_data,
                }
            )


def test_valid_subscribe_unsubscribe_and_ping_messages():
    """Test subscribe, unsubscribe (with channel or eventType), and ping messages."""
    sub1 = client_message_adapter.validate_python({"type": "subscribe", "channel": "chat"})
    assert isinstance(sub1, SubscribeMessage)
    assert sub1.channel == "chat"

    sub2 = client_message_adapter.validate_python({"type": "subscribe", "eventType": "updates"})
    assert isinstance(sub2, SubscribeMessage)
    assert sub2.channel == "updates"

    unsub1 = client_message_adapter.validate_python({"type": "unsubscribe", "channel": "chat"})
    assert isinstance(unsub1, UnsubscribeMessage)
    assert unsub1.channel == "chat"

    unsub2 = client_message_adapter.validate_python({"type": "unsubscribe", "eventType": "updates"})
    assert isinstance(unsub2, UnsubscribeMessage)
    assert unsub2.channel == "updates"

    ping = client_message_adapter.validate_python({"type": "ping", "ts": 123456.789})
    assert isinstance(ping, PingMessage)
    assert ping.ts == 123456.789


def test_invalid_message_missing_discriminator():
    """Test that messages without a type fail validation."""
    data = {
        "callbackId": "123",
    }
    with pytest.raises(ValidationError):
        client_message_adapter.validate_python(data)


def test_invalid_message_wrong_discriminator():
    """Test that messages with an invalid type fail validation."""
    data = {
        "type": "invalid_type",
    }
    with pytest.raises(ValidationError):
        client_message_adapter.validate_python(data)


def test_invalid_callback_message_missing_id():
    """Test that callback message missing callbackId fails validation."""
    data = {
        "type": "callback",
    }
    with pytest.raises(ValidationError):
        client_message_adapter.validate_python(data)


def test_websocket_validation_error_response_debug_true():
    """Test that sending invalid message over WS returns details when debug=True."""
    ui = RefastApp(debug=True)

    @ui.page("/")
    def home(ctx):
        return Button("Click")

    app = FastAPI()
    app.include_router(ui.router)
    client = TestClient(app)

    with client.websocket_connect("/ws") as ws:
        # Send invalid message (missing callbackId)
        ws.send_json(
            {
                "type": "callback",
                "data": {},
            }
        )
        # Expect a validation_error response with details in debug mode
        resp = ws.receive_json()
        assert resp["type"] == "validation_error"
        assert "details" in resp
        assert len(resp["details"]) > 0
        err = resp["details"][0]
        assert "callbackId" in err["loc"] or "callback_id" in err["loc"]


def test_websocket_validation_error_hides_details_when_debug_false():
    """Test that validation_error hides internal schema details when debug=False."""
    ui = RefastApp(debug=False)

    @ui.page("/")
    def home(ctx):
        return Button("Click")

    app = FastAPI()
    app.include_router(ui.router)
    client = TestClient(app)

    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "callback", "data": {}})
        resp = ws.receive_json()
        assert resp["type"] == "validation_error"
        assert "details" not in resp
        assert "message" in resp

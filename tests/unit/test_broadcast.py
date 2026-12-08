"""Tests for BroadcastManager."""

from unittest.mock import AsyncMock

import pytest

from refast.events.broadcast import BroadcastManager, BroadcastMessage
from refast.events.stream import EventStream, WebSocketConnection


class TestBroadcastMessage:
    """Tests for BroadcastMessage class."""

    def test_broadcast_message_creation(self):
        """Test creating a broadcast message."""
        msg = BroadcastMessage(
            channel="room:1",
            event_type="message",
            data={"text": "Hello"},
        )
        assert msg.channel == "room:1"
        assert msg.event_type == "message"
        assert msg.data["text"] == "Hello"
        assert msg.exclude_session is None

    def test_broadcast_message_with_exclude(self):
        """Test broadcast message with exclusion."""
        msg = BroadcastMessage(
            channel="",
            event_type="notification",
            data={},
            exclude_session="session-123",
        )
        assert msg.exclude_session == "session-123"


class TestBroadcastManager:
    """Tests for BroadcastManager class."""

    def test_init_without_stream(self):
        """Test initialization without stream."""
        broadcaster = BroadcastManager()
        assert broadcaster.stream is None
        assert broadcaster._running is False

    def test_init_with_stream(self):
        """Test initialization with stream."""
        stream = EventStream()
        broadcaster = BroadcastManager(stream)
        assert broadcaster.stream is stream

    @pytest.mark.asyncio
    async def test_broadcast_without_stream(self):
        """Test broadcast without stream returns 0."""
        broadcaster = BroadcastManager()
        count = await broadcaster.broadcast("test:event", {})
        assert count == 0

    @pytest.mark.asyncio
    async def test_broadcast_to_all(self):
        """Test broadcasting to all connections."""
        stream = EventStream()
        broadcaster = BroadcastManager(stream)

        conn1 = WebSocketConnection(connected=True)
        conn1.send = AsyncMock(return_value=True)
        conn2 = WebSocketConnection(connected=True)
        conn2.send = AsyncMock(return_value=True)

        stream._connections[conn1.id] = conn1
        stream._connections[conn2.id] = conn2

        count = await broadcaster.broadcast("test:event", {"value": 1})

        assert count == 2
        conn1.send.assert_called_once()
        conn2.send.assert_called_once()

    @pytest.mark.asyncio
    async def test_broadcast_with_exclude(self):
        """Test broadcasting with session exclusion."""
        stream = EventStream()
        broadcaster = BroadcastManager(stream)

        conn1 = WebSocketConnection(connected=True, session_id="session1")
        conn1.send = AsyncMock(return_value=True)
        conn2 = WebSocketConnection(connected=True, session_id="session2")
        conn2.send = AsyncMock(return_value=True)

        stream._connections[conn1.id] = conn1
        stream._connections[conn2.id] = conn2

        count = await broadcaster.broadcast(
            "test:event",
            {},
            exclude_session="session1",
        )

        assert count == 1
        conn1.send.assert_not_called()
        conn2.send.assert_called_once()

    @pytest.mark.asyncio
    async def test_broadcast_to_channel(self):
        """Test broadcasting to channel subscribers."""
        stream = EventStream()
        broadcaster = BroadcastManager(stream)

        conn1 = WebSocketConnection(connected=True)
        conn1.subscribe("room:1")
        conn1.send = AsyncMock(return_value=True)

        conn2 = WebSocketConnection(connected=True)
        conn2.send = AsyncMock(return_value=True)

        stream._connections[conn1.id] = conn1
        stream._connections[conn2.id] = conn2

        count = await broadcaster.broadcast_to_channel(
            "room:1",
            "message",
            {"text": "Hello"},
        )

        assert count == 1
        conn1.send.assert_called_once()
        conn2.send.assert_not_called()

    @pytest.mark.asyncio
    async def test_broadcast_to_channel_with_exclude(self):
        """Test channel broadcast with session exclusion."""
        stream = EventStream()
        broadcaster = BroadcastManager(stream)

        conn1 = WebSocketConnection(connected=True, session_id="session1")
        conn1.subscribe("room:1")
        conn1.send = AsyncMock(return_value=True)

        conn2 = WebSocketConnection(connected=True, session_id="session2")
        conn2.subscribe("room:1")
        conn2.send = AsyncMock(return_value=True)

        stream._connections[conn1.id] = conn1
        stream._connections[conn2.id] = conn2

        count = await broadcaster.broadcast_to_channel(
            "room:1",
            "message",
            {},
            exclude_session="session1",
        )

        assert count == 1
        conn1.send.assert_not_called()
        conn2.send.assert_called_once()

    @pytest.mark.asyncio
    async def test_broadcast_to_channel_without_stream(self):
        """Test channel broadcast without stream."""
        broadcaster = BroadcastManager()
        count = await broadcaster.broadcast_to_channel("room:1", "test", {})
        assert count == 0

    @pytest.mark.asyncio
    async def test_broadcast_to_session(self):
        """Test broadcasting to specific session."""
        stream = EventStream()
        broadcaster = BroadcastManager(stream)

        conn1 = WebSocketConnection(connected=True, session_id="session1")
        conn1.send = AsyncMock(return_value=True)
        conn2 = WebSocketConnection(connected=True, session_id="session1")
        conn2.send = AsyncMock(return_value=True)
        conn3 = WebSocketConnection(connected=True, session_id="session2")
        conn3.send = AsyncMock(return_value=True)

        stream._connections[conn1.id] = conn1
        stream._connections[conn2.id] = conn2
        stream._connections[conn3.id] = conn3
        stream._session_connections["session1"] = {conn1.id, conn2.id}
        stream._session_connections["session2"] = {conn3.id}

        count = await broadcaster.broadcast_to_session(
            "session1",
            "notification",
            {"message": "Hello"},
        )

        assert count == 2
        conn1.send.assert_called_once()
        conn2.send.assert_called_once()
        conn3.send.assert_not_called()

    @pytest.mark.asyncio
    async def test_broadcast_to_session_without_stream(self):
        """Test session broadcast without stream."""
        broadcaster = BroadcastManager()
        count = await broadcaster.broadcast_to_session("session1", "test", {})
        assert count == 0

    def test_queue_broadcast(self):
        """Test queuing a broadcast."""
        stream = EventStream()
        broadcaster = BroadcastManager(stream)

        broadcaster.queue_broadcast(
            "room:1",
            "message",
            {"text": "Hello"},
            exclude_session="session1",
        )

        assert not broadcaster._queue.empty()
        msg = broadcaster._queue.get_nowait()
        assert msg.channel == "room:1"
        assert msg.event_type == "message"
        assert msg.data["text"] == "Hello"
        assert msg.exclude_session == "session1"

    @pytest.mark.asyncio
    async def test_start_stop(self):
        """Test starting and stopping the manager."""
        stream = EventStream()
        broadcaster = BroadcastManager(stream)

        await broadcaster.start()
        assert broadcaster._running is True
        assert broadcaster._task is not None

        await broadcaster.stop()
        assert broadcaster._running is False

    @pytest.mark.asyncio
    async def test_start_when_already_running(self):
        """Test starting when already running."""
        stream = EventStream()
        broadcaster = BroadcastManager(stream)

        await broadcaster.start()
        task1 = broadcaster._task

        await broadcaster.start()  # Should be a no-op
        task2 = broadcaster._task

        assert task1 is task2

        await broadcaster.stop()


class TestBroadcastManagerResilience:
    """Tests for BroadcastManager queue bounds, fanout timeouts, eviction, and PubSub."""

    @pytest.mark.asyncio
    async def test_bounded_queue_handles_queue_full_cleanly(self):
        """queue_broadcast bounds queue size and returns False on QueueFull."""
        broadcaster = BroadcastManager(maxsize=2)
        assert broadcaster.queue_broadcast("", "e1", {"n": 1}) is True
        assert broadcaster.queue_broadcast("", "e2", {"n": 2}) is True
        assert broadcaster.queue_broadcast("", "e3", {"n": 3}) is False
        assert broadcaster._queue.qsize() == 2

    @pytest.mark.asyncio
    async def test_process_queue_calls_task_done_even_on_error(self):
        """_process_queue calls task_done() in finally even if broadcast raises."""
        import asyncio

        stream = EventStream()
        broadcaster = BroadcastManager(stream, maxsize=10)
        broadcaster.broadcast = AsyncMock(side_effect=RuntimeError("send failed"))  # type: ignore[method-assign]

        await broadcaster.start()
        try:
            broadcaster.queue_broadcast("", "test:err", {"x": 1})
            await asyncio.wait_for(broadcaster._queue.join(), timeout=2.0)
        finally:
            await broadcaster.stop()

    @pytest.mark.asyncio
    async def test_broadcast_snapshot_and_slow_consumer_eviction(self):
        """Slow consumer times out concurrently and is evicted from stream."""
        import asyncio
        import time

        stream = EventStream()
        broadcaster = BroadcastManager(stream, send_timeout=0.05)

        fast_ws = AsyncMock()
        slow_ws = AsyncMock()

        async def slow_send(_data):
            await asyncio.sleep(1.0)

        slow_ws.send_json.side_effect = slow_send

        fast = WebSocketConnection(
            connected=True, websocket=fast_ws, session_id="s-fast", send_timeout=0.05
        )
        slow = WebSocketConnection(
            connected=True, websocket=slow_ws, session_id="s-slow", send_timeout=0.05
        )
        stream._connections[fast.id] = fast
        stream._connections[slow.id] = slow
        stream._session_connections["s-fast"] = {fast.id}
        stream._session_connections["s-slow"] = {slow.id}

        start = time.monotonic()
        count = await broadcaster.broadcast("notify", {"ok": True})
        elapsed = time.monotonic() - start

        assert count == 1
        assert elapsed < 0.5
        assert fast.id in stream._connections
        assert slow.id not in stream._connections
        assert "s-slow" not in stream._session_connections

    @pytest.mark.asyncio
    async def test_pubsub_backend_publish_subscribe_and_close(self):
        """BroadcastManager integrates with PubSubBackend without echo loops."""
        from refast.events.broadcast import PubSubBackend

        class InMemoryPubSub:
            def __init__(self):
                self.published: list[BroadcastMessage] = []
                self.handler = None
                self.closed = False

            async def publish(self, message: BroadcastMessage) -> None:
                self.published.append(message)

            async def subscribe(self, handler) -> None:
                self.handler = handler

            async def close(self) -> None:
                self.closed = True

        pubsub = InMemoryPubSub()
        assert isinstance(pubsub, PubSubBackend)

        stream = EventStream()
        conn = WebSocketConnection(connected=True)
        conn.subscribe("room:1")
        conn.send = AsyncMock(return_value=True)
        stream._connections[conn.id] = conn

        broadcaster = BroadcastManager(stream, pubsub=pubsub)
        await broadcaster.start()
        assert pubsub.handler is not None

        # Publishing locally pushes to pubsub
        await broadcaster.broadcast_to_channel("room:1", "chat", {"msg": "hi"})
        assert len(pubsub.published) == 1
        assert pubsub.published[0].channel == "room:1"

        # Receiving remote pubsub message delivers locally WITHOUT re-publishing
        remote_msg = BroadcastMessage(channel="room:1", event_type="remote", data={"msg": "peer"})
        await pubsub.handler(remote_msg)
        assert len(pubsub.published) == 1  # No echo loop
        assert conn.send.await_count == 2

        await broadcaster.stop()
        assert pubsub.closed is True


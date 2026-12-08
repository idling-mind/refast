"""Broadcast manager for sending events to all clients."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from refast.events.stream import EventStream, WebSocketConnection
from refast.events.types import Event
from refast.utils.json_safe import sanitize_json_value

logger = logging.getLogger(__name__)


@dataclass
class BroadcastMessage:
    """
    A message to broadcast.

    Attributes:
        channel: The channel to broadcast to (empty for all)
        event_type: The type of event
        data: The event data (or full wire payload when ``raw_payload=True``)
        exclude_session: Session ID to exclude from broadcast
        raw_payload: When True, deliver ``data`` verbatim over WebSocket instead of
            wrapping in an :class:`Event` envelope.
    """

    channel: str
    event_type: str
    data: dict[str, Any]
    exclude_session: str | None = None
    raw_payload: bool = False


@runtime_checkable
class PubSubBackend(Protocol):
    """Protocol for multi-worker Pub/Sub broadcast backends (e.g., Redis Pub/Sub)."""

    async def publish(self, message: BroadcastMessage) -> None:
        """Publish a broadcast message to peer workers."""
        ...

    async def subscribe(
        self, handler: Callable[[BroadcastMessage], Awaitable[None]]
    ) -> None:
        """Subscribe to peer-worker broadcast messages and invoke *handler*."""
        ...

    async def close(self) -> None:
        """Close the Pub/Sub backend and release resources."""
        ...


class BroadcastManager:
    """
    Manages broadcasting events to all connected clients.

    Supports:
    - Concurrent, timeout-bounded broadcast to all clients
    - Broadcast to specific channels
    - Exclude specific sessions
    - Bounded async broadcast queue with clean QueueFull handling
    - Optional ``PubSubBackend`` hook for multi-worker fanout

    Example:
        ```python
        broadcaster = BroadcastManager(stream)

        # Broadcast to all
        await broadcaster.broadcast("notification", {"message": "Hello everyone!"})

        # Broadcast to channel subscribers
        await broadcaster.broadcast_to_channel(
            "room:123", "message", {"text": "Hi room!"}
        )
        ```
    """

    def __init__(
        self,
        stream: EventStream | None = None,
        maxsize: int = 1000,
        *,
        send_timeout: float = 5.0,
        max_concurrent_sends: int = 64,
        pubsub: PubSubBackend | None = None,
    ):
        """
        Initialize the broadcast manager.

        Args:
            stream: The EventStream for WebSocket connections
            maxsize: Maximum number of queued broadcast messages (0 = unbounded)
            send_timeout: Per-connection send timeout in seconds
            max_concurrent_sends: Maximum concurrent sends during fanout
            pubsub: Optional PubSubBackend for cross-worker broadcasting
        """
        self.stream = stream
        self.maxsize = maxsize
        self.send_timeout = send_timeout
        self.max_concurrent_sends = max(1, max_concurrent_sends)
        self.pubsub = pubsub
        self._queue: asyncio.Queue[BroadcastMessage] = asyncio.Queue(maxsize=maxsize)
        self._running = False
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Start the broadcast processor and optional Pub/Sub subscription."""
        if self._running:
            return

        self._running = True
        if self.pubsub is not None:
            await self.pubsub.subscribe(self._handle_pubsub_message)
        self._task = asyncio.create_task(self._process_queue())
        logger.info("Broadcast manager started")

    async def stop(self) -> None:
        """Stop the broadcast processor and close optional Pub/Sub backend."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self.pubsub is not None:
            await self.pubsub.close()
        logger.info("Broadcast manager stopped")

    async def _handle_pubsub_message(self, message: BroadcastMessage) -> None:
        """Deliver a message received from the Pub/Sub backend to local connections."""
        await self._deliver_local(message)

    async def _fanout_event(
        self,
        connections: list[WebSocketConnection],
        event: Event,
        *,
        session_id: str | None = None,
    ) -> int:
        """Send *event* concurrently to *connections* and evict failed/stalled ones."""
        if not connections:
            return 0

        semaphore = asyncio.Semaphore(self.max_concurrent_sends)

        async def _deliver(conn: WebSocketConnection) -> bool:
            async with semaphore:
                try:
                    return await asyncio.wait_for(
                        conn.send_event(event),
                        timeout=self.send_timeout,
                    )
                except TimeoutError:
                    logger.warning(
                        f"Timed out broadcasting to connection {conn.id} after {self.send_timeout}s"
                    )
                    conn.connected = False
                    return False

        results = await asyncio.gather(
            *(_deliver(conn) for conn in connections),
            return_exceptions=True,
        )

        count = 0
        for conn, result in zip(connections, results):
            if result is True:
                count += 1
            else:
                if isinstance(result, BaseException):
                    logger.error(f"Error broadcasting to connection {conn.id}: {result}")
                if self.stream is not None:
                    self.stream.evict_connection(conn, session_id=session_id)
                else:
                    conn.connected = False

        return count

    async def _fanout_payload(
        self,
        connections: list[WebSocketConnection],
        payload: dict[str, Any],
        *,
        session_id: str | None = None,
    ) -> int:
        """Send raw *payload* concurrently to *connections* and evict failed/stalled ones."""
        if not connections:
            return 0

        safe_payload = sanitize_json_value(payload)
        semaphore = asyncio.Semaphore(self.max_concurrent_sends)

        async def _deliver(conn: WebSocketConnection) -> bool:
            async with semaphore:
                try:
                    return await asyncio.wait_for(
                        conn.send(safe_payload),
                        timeout=self.send_timeout,
                    )
                except TimeoutError:
                    logger.warning(
                        f"Timed out broadcasting to connection {conn.id} after {self.send_timeout}s"
                    )
                    conn.connected = False
                    return False

        results = await asyncio.gather(
            *(_deliver(conn) for conn in connections),
            return_exceptions=True,
        )

        count = 0
        for conn, result in zip(connections, results):
            if result is True:
                count += 1
            else:
                if isinstance(result, BaseException):
                    logger.error(f"Error broadcasting to connection {conn.id}: {result}")
                if self.stream is not None:
                    self.stream.evict_connection(conn, session_id=session_id)
                else:
                    conn.connected = False

        return count

    async def _deliver_local(self, message: BroadcastMessage) -> int:
        """Deliver *message* to local stream connections without re-publishing to Pub/Sub."""
        if not self.stream:
            return 0

        snapshot = list(self.stream._connections.values())
        targets = [
            conn
            for conn in snapshot
            if not (message.exclude_session and conn.session_id == message.exclude_session)
            and (not message.channel or conn.is_subscribed(message.channel))
        ]
        if message.raw_payload:
            return await self._fanout_payload(targets, message.data)

        event = Event(
            type=message.event_type,
            data=message.data,
            source="server",
        )
        return await self._fanout_event(targets, event)

    async def broadcast_raw(
        self,
        payload: dict[str, Any],
        *,
        event_type: str = "",
        channel: str = "",
        exclude_session: str | None = None,
        exclude_connection_id: str | None = None,
        exclude_websocket: Any = None,
    ) -> int:
        """Broadcast a raw JSON wire payload to local connections and optional Pub/Sub.

        Used by :meth:`Context.broadcast` and :meth:`Context.broadcast_theme` so
        protocol envelopes (``{"type": "event", ...}`` and ``{"type": "theme_update", ...}``)
        share EventStream fanout/eviction and cross-worker Pub/Sub delivery.
        """
        if not self.stream and self.pubsub is None:
            return 0

        safe_payload = sanitize_json_value(payload)
        count = 0
        if self.stream:
            snapshot = list(self.stream._connections.values())
            targets = [
                conn
                for conn in snapshot
                if not (exclude_session and conn.session_id == exclude_session)
                and not (exclude_connection_id and conn.id == exclude_connection_id)
                and not (exclude_websocket is not None and conn.websocket == exclude_websocket)
                and (not channel or conn.is_subscribed(channel))
            ]
            count = await self._fanout_payload(targets, safe_payload)

        if self.pubsub is not None:
            await self.pubsub.publish(
                BroadcastMessage(
                    channel=channel,
                    event_type=event_type or str(safe_payload.get("type", "")),
                    data=safe_payload,
                    exclude_session=exclude_session,
                    raw_payload=True,
                )
            )

        return count

    async def broadcast(
        self,
        event_type: str,
        data: dict[str, Any],
        exclude_session: str | None = None,
    ) -> int:
        """
        Broadcast an event to all connected clients.

        Args:
            event_type: Type of event to broadcast
            data: Event data
            exclude_session: Optional session to exclude

        Returns:
            Number of local clients that received the broadcast
        """
        if not self.stream and self.pubsub is None:
            logger.warning("No stream configured for broadcast")
            return 0

        count = 0
        if self.stream:
            event = Event(
                type=event_type,
                data=data,
                source="server",
            )
            snapshot = list(self.stream._connections.values())
            targets = [
                conn
                for conn in snapshot
                if not (exclude_session and conn.session_id == exclude_session)
            ]
            count = await self._fanout_event(targets, event)

        if self.pubsub is not None:
            await self.pubsub.publish(
                BroadcastMessage(
                    channel="",
                    event_type=event_type,
                    data=data,
                    exclude_session=exclude_session,
                )
            )

        logger.debug(f"Broadcast {event_type} to {count} clients")
        return count

    async def broadcast_to_channel(
        self,
        channel: str,
        event_type: str,
        data: dict[str, Any],
        exclude_session: str | None = None,
    ) -> int:
        """
        Broadcast to clients subscribed to a specific channel.

        Args:
            channel: The channel name
            event_type: Type of event
            data: Event data
            exclude_session: Optional session to exclude

        Returns:
            Number of local clients that received the broadcast
        """
        if not self.stream and self.pubsub is None:
            return 0

        count = 0
        if self.stream:
            event = Event(
                type=event_type,
                data=data,
                source="server",
            )
            snapshot = list(self.stream._connections.values())
            targets = [
                conn
                for conn in snapshot
                if not (exclude_session and conn.session_id == exclude_session)
                and conn.is_subscribed(channel)
            ]
            count = await self._fanout_event(targets, event)

        if self.pubsub is not None:
            await self.pubsub.publish(
                BroadcastMessage(
                    channel=channel,
                    event_type=event_type,
                    data=data,
                    exclude_session=exclude_session,
                )
            )

        return count

    async def broadcast_to_session(
        self,
        session_id: str,
        event_type: str,
        data: dict[str, Any],
    ) -> int:
        """
        Send an event to all connections for a specific session.

        Args:
            session_id: The session ID
            event_type: Type of event
            data: Event data

        Returns:
            Number of connections that received the event
        """
        if not self.stream:
            return 0

        event = Event(
            type=event_type,
            data=data,
            source="server",
        )
        targets = list(self.stream.get_session_connections(session_id))
        return await self._fanout_event(targets, event, session_id=session_id)

    def queue_broadcast(
        self,
        channel: str,
        event_type: str,
        data: dict[str, Any],
        exclude_session: str | None = None,
    ) -> bool:
        """
        Queue a broadcast for async processing.

        Args:
            channel: The channel (empty for all clients)
            event_type: Type of event
            data: Event data
            exclude_session: Optional session to exclude

        Returns:
            True if queued, False if dropped because the queue is full
        """
        message = BroadcastMessage(
            channel=channel,
            event_type=event_type,
            data=data,
            exclude_session=exclude_session,
        )
        try:
            self._queue.put_nowait(message)
            return True
        except asyncio.QueueFull:
            logger.warning(
                "Broadcast queue full (maxsize=%s); dropping event %r on channel %r",
                self.maxsize,
                event_type,
                channel,
            )
            return False

    async def _process_queue(self) -> None:
        """Process queued broadcasts."""
        while self._running:
            try:
                message = await asyncio.wait_for(
                    self._queue.get(),
                    timeout=1.0,
                )
            except TimeoutError:
                continue
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error(f"Error getting broadcast from queue: {e}")
                continue

            try:
                if message.channel:
                    await self.broadcast_to_channel(
                        message.channel,
                        message.event_type,
                        message.data,
                        message.exclude_session,
                    )
                else:
                    await self.broadcast(
                        message.event_type,
                        message.data,
                        message.exclude_session,
                    )
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error(f"Error processing broadcast: {e}")
            finally:
                self._queue.task_done()

"""WebSocket streaming and connection management."""

import asyncio
import logging
import urllib.parse
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from fastapi import WebSocket, WebSocketDisconnect

from refast.events.types import Event

if TYPE_CHECKING:
    from refast.app import RefastApp

logger = logging.getLogger(__name__)


def _normalize_origin(origin: str) -> tuple[str, str] | None:
    """Parse and normalize an HTTP(S) Origin header to ``(scheme, host[:port])``.

    Returns ``None`` for invalid, non-HTTP(S), or ``"null"`` origins.
    """
    if not origin or not isinstance(origin, str):
        return None
    trimmed = origin.strip()
    if not trimmed or trimmed.lower() == "null":
        return None
    try:
        parsed = urllib.parse.urlsplit(trimmed)
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        return None
    if not parsed.hostname:
        return None
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    host = parsed.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    default_port = 443 if scheme == "https" else 80
    if port is not None and port != default_port:
        netloc = f"{host}:{port}"
    else:
        netloc = host
    return scheme, netloc


def _normalize_host(host_header: str, scheme: str) -> str | None:
    """Normalize a request ``Host`` header for comparison against a normalized Origin."""
    if not host_header:
        return None
    try:
        parsed = urllib.parse.urlsplit(f"{scheme}://{host_header.strip()}")
    except ValueError:
        return None
    if not parsed.hostname:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    host = parsed.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    default_port = 443 if scheme == "https" else 80
    if port is not None and port != default_port:
        return f"{host}:{port}"
    return host


@dataclass
class WebSocketConnection:
    """
    Represents a WebSocket connection.

    Tracks connection state, session, and subscriptions.

    Attributes:
        id: Unique identifier for this connection
        websocket: The FastAPI WebSocket instance
        session_id: Session ID if authenticated
        subscriptions: Set of channels the connection is subscribed to
        connected: Whether the connection is active
        metadata: Additional connection metadata
        send_timeout: Maximum seconds to wait for a single WebSocket send
    """

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    websocket: WebSocket | None = None
    session_id: str | None = None
    subscriptions: set[str] = field(default_factory=set)
    connected: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)
    send_timeout: float = 5.0

    async def send(self, data: dict[str, Any]) -> bool:
        """
        Send data to the client with a send timeout.

        Args:
            data: The data to send

        Returns:
            True if successful, False otherwise
        """
        if not self.connected or not self.websocket:
            return False

        try:
            await asyncio.wait_for(
                self.websocket.send_json(data),
                timeout=self.send_timeout,
            )
            return True
        except TimeoutError:
            logger.warning(
                f"Timed out sending to connection {self.id} after {self.send_timeout}s"
            )
            self.connected = False
            return False
        except Exception as e:
            logger.error(f"Error sending to connection {self.id}: {e}")
            self.connected = False
            return False

    async def send_event(self, event: Event) -> bool:
        """
        Send an event to the client.

        Args:
            event: The event to send

        Returns:
            True if successful, False otherwise
        """
        return await self.send(event.to_dict())

    def subscribe(self, channel: str) -> None:
        """
        Subscribe to an event channel.

        Args:
            channel: The channel name
        """
        self.subscriptions.add(channel)

    def unsubscribe(self, channel: str) -> None:
        """
        Unsubscribe from an event channel.

        Args:
            channel: The channel name
        """
        self.subscriptions.discard(channel)

    def is_subscribed(self, channel: str) -> bool:
        """
        Check if subscribed to a channel.

        Args:
            channel: The channel name

        Returns:
            True if subscribed
        """
        return channel in self.subscriptions


class EventStream:
    """
    Manages WebSocket connections and event streaming.

    Provides:
    - Connection lifecycle management with optional Origin validation
    - Message routing
    - Concurrent, timeout-bounded stream delivery with dead connection eviction

    Example:
        ```python
        stream = EventStream(app)

        async with stream.connection(websocket) as conn:
            async for message in stream.receive(conn):
                await stream.handle_message(conn, message)
        ```
    """

    def __init__(
        self,
        app: "RefastApp | None" = None,
        *,
        allowed_origins: list[str] | None = None,
        send_timeout: float = 5.0,
        max_concurrent_sends: int = 64,
    ):
        """
        Initialize the event stream.

        Args:
            app: Optional RefastApp instance
            allowed_origins: Optional allowed Origin list (``None`` enforces
                same-origin when an ``Origin`` header is present; ``["*"]``
                allows all origins). Defaults to ``app.allowed_origins`` if
                ``app`` is provided.
            send_timeout: Per-connection send timeout in seconds.
            max_concurrent_sends: Maximum concurrent sends during fanout.
        """
        self.app = app
        self.allowed_origins: list[str] | None = (
            list(allowed_origins)
            if allowed_origins is not None
            else (getattr(app, "allowed_origins", None) if app is not None else None)
        )
        self.send_timeout = send_timeout
        self.max_concurrent_sends = max(1, max_concurrent_sends)
        self._connections: dict[str, WebSocketConnection] = {}
        self._session_connections: dict[str, set[str]] = {}

    @property
    def connection_count(self) -> int:
        """Number of active connections."""
        return len(self._connections)

    def get_connection(self, connection_id: str) -> WebSocketConnection | None:
        """
        Get a connection by ID.

        Args:
            connection_id: The connection ID

        Returns:
            The connection or None
        """
        return self._connections.get(connection_id)

    def get_session_connections(self, session_id: str) -> list[WebSocketConnection]:
        """
        Get all connections for a session.

        Args:
            session_id: The session ID

        Returns:
            List of connections for the session
        """
        conn_ids = list(self._session_connections.get(session_id, set()))
        return [self._connections[cid] for cid in conn_ids if cid in self._connections]

    def get_all_connections(self) -> list[WebSocketConnection]:
        """
        Get all active connections.

        Returns:
            List of all connections
        """
        return list(self._connections.values())

    def evict_connection(
        self, conn: WebSocketConnection, session_id: str | None = None
    ) -> None:
        """Mark *conn* disconnected and remove it from connection and session maps."""
        conn.connected = False
        self._connections.pop(conn.id, None)
        sid = session_id if session_id is not None else conn.session_id
        if sid and sid in self._session_connections:
            session_conns = self._session_connections[sid]
            session_conns.discard(conn.id)
            if not session_conns:
                del self._session_connections[sid]

    def _is_origin_allowed(
        self,
        websocket: WebSocket,
        allowed_origins: list[str] | None = None,
    ) -> bool:
        """Validate WebSocket handshake ``Origin`` header before accept."""
        headers = getattr(websocket, "headers", None)
        origin = headers.get("origin") if hasattr(headers, "get") else None
        if origin is None:
            return True

        effective_allowed = (
            allowed_origins if allowed_origins is not None else self.allowed_origins
        )
        if effective_allowed is not None:
            if "*" in effective_allowed:
                return True
            norm_origin = _normalize_origin(origin)
            if norm_origin is None:
                return False
            allowed_norm = {_normalize_origin(o) for o in effective_allowed}
            allowed_norm.discard(None)
            return norm_origin in allowed_norm

        norm_origin = _normalize_origin(origin)
        if norm_origin is None:
            return False
        origin_scheme, origin_netloc = norm_origin

        scope = getattr(websocket, "scope", None) or {}
        ws_scheme = str(scope.get("scheme", "ws")).lower() if hasattr(scope, "get") else "ws"
        if ws_scheme == "wss" and origin_scheme != "https":
            return False

        host_header = headers.get("host") if hasattr(headers, "get") else None
        if not host_header:
            url = getattr(websocket, "url", None)
            host_header = getattr(url, "netloc", None)
        if not host_header:
            return False
        norm_host = _normalize_host(str(host_header), origin_scheme)
        if norm_host is None:
            return False

        return origin_netloc == norm_host

    @asynccontextmanager
    async def connection(
        self,
        websocket: WebSocket,
        session_id: str | None = None,
        *,
        allowed_origins: list[str] | None = None,
    ) -> AsyncIterator[WebSocketConnection]:
        """
        Context manager for WebSocket connection lifecycle.

        Example:
            ```python
            async with stream.connection(websocket, session_id) as conn:
                # Connection is active
                await process_messages(conn)
            # Connection is automatically cleaned up
            ```

        Args:
            websocket: The FastAPI WebSocket
            session_id: Optional session ID
            allowed_origins: Optional override for allowed WebSocket origins

        Yields:
            The WebSocket connection
        """
        if not self._is_origin_allowed(websocket, allowed_origins=allowed_origins):
            headers = getattr(websocket, "headers", None)
            origin = headers.get("origin") if hasattr(headers, "get") else None
            logger.warning("Rejected WebSocket connection from disallowed Origin: %r", origin)
            await websocket.close(code=1008)
            yield WebSocketConnection(
                websocket=websocket,
                session_id=session_id,
                connected=False,
                send_timeout=self.send_timeout,
            )
            return

        conn = WebSocketConnection(
            websocket=websocket,
            session_id=session_id,
            send_timeout=self.send_timeout,
        )

        try:
            await websocket.accept()
            conn.connected = True

            # Register connection
            self._connections[conn.id] = conn
            if session_id:
                if session_id not in self._session_connections:
                    self._session_connections[session_id] = set()
                self._session_connections[session_id].add(conn.id)

            logger.info(f"WebSocket connected: {conn.id}")
            yield conn

        except WebSocketDisconnect:
            logger.info(f"WebSocket disconnected: {conn.id}")
        except Exception as e:
            logger.error(f"WebSocket error: {e}")
            raise
        finally:
            self.evict_connection(conn, session_id=session_id)
            logger.info(f"WebSocket cleaned up: {conn.id}")

    async def receive(self, conn: WebSocketConnection) -> AsyncIterator[dict[str, Any]]:
        """
        Async generator to receive messages from a connection.

        Example:
            ```python
            async for message in stream.receive(conn):
                await handle_message(message)
            ```

        Args:
            conn: The WebSocket connection

        Yields:
            Received messages as dictionaries
        """
        if not conn.websocket:
            return

        try:
            while conn.connected:
                data = await conn.websocket.receive_json()
                yield data
        except WebSocketDisconnect:
            conn.connected = False
        except Exception as e:
            logger.error(f"Error receiving from {conn.id}: {e}")
            conn.connected = False

    async def _fanout_send(
        self,
        connections: list[WebSocketConnection],
        data: dict[str, Any],
        *,
        session_id: str | None = None,
    ) -> int:
        """Send *data* concurrently to *connections* with bounded concurrency and eviction."""
        if not connections:
            return 0

        semaphore = asyncio.Semaphore(self.max_concurrent_sends)

        async def _deliver(conn: WebSocketConnection) -> bool:
            async with semaphore:
                try:
                    return await asyncio.wait_for(
                        conn.send(data),
                        timeout=self.send_timeout,
                    )
                except TimeoutError:
                    logger.warning(
                        f"Timed out sending to connection {conn.id} after {self.send_timeout}s"
                    )
                    conn.connected = False
                    return False

        results = await asyncio.gather(
            *(_deliver(conn) for conn in connections),
            return_exceptions=True,
        )

        success_count = 0
        for conn, result in zip(connections, results):
            if result is True:
                success_count += 1
            else:
                if isinstance(result, BaseException):
                    logger.error(f"Error sending to connection {conn.id}: {result}")
                self.evict_connection(conn, session_id=session_id)

        return success_count

    async def send_to_session(
        self,
        session_id: str,
        data: dict[str, Any],
    ) -> int:
        """
        Send data to all connections for a session.

        Args:
            session_id: The session ID
            data: The data to send

        Returns:
            Number of successful sends
        """
        connections = self.get_session_connections(session_id)
        return await self._fanout_send(connections, data, session_id=session_id)

    async def send_to_subscribers(
        self,
        channel: str,
        data: dict[str, Any],
    ) -> int:
        """
        Send data to all connections subscribed to a channel.

        Args:
            channel: The channel name
            data: The data to send

        Returns:
            Number of successful sends
        """
        connections = [
            conn for conn in list(self._connections.values()) if conn.is_subscribed(channel)
        ]
        return await self._fanout_send(connections, data)

    async def broadcast(self, data: dict[str, Any]) -> int:
        """
        Broadcast data to all connected clients.

        Args:
            data: The data to send

        Returns:
            Number of successful sends
        """
        connections = list(self._connections.values())
        return await self._fanout_send(connections, data)

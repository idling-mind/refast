"""WebSocket handshake, rate-limiting, and bounded message-loop orchestration."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from refast.models.messages import client_message_adapter
from refast.security.origin import validate_websocket_request_origin
from refast.utils.json_safe import sanitize_json_value

if TYPE_CHECKING:
    from refast.app import RefastApp
    from refast.context import Context

logger = logging.getLogger(__name__)

_DEFAULT_WS_RATE_BURST = 120
_DEFAULT_WS_RATE_PER_SEC = 60.0


class _TokenBucket:
    """Simple per-connection monotonic token-bucket rate limiter."""

    def __init__(self, capacity: float, refill_rate: float) -> None:
        self.capacity = float(capacity)
        self.refill_rate = float(refill_rate)
        self._tokens = float(capacity)
        self._last_refill = time.monotonic()

    def consume(self, tokens: float = 1.0) -> bool:
        now = time.monotonic()
        elapsed = max(0.0, now - self._last_refill)
        self._last_refill = now
        self._tokens = min(self.capacity, self._tokens + elapsed * self.refill_rate)
        if self._tokens >= tokens:
            self._tokens -= tokens
            return True
        return False


async def safe_send_json(websocket: WebSocket, payload: dict[str, Any]) -> bool:
    """Send JSON-sanitized payload over WebSocket, suppressing disconnect errors."""
    try:
        await websocket.send_json(sanitize_json_value(payload))
        return True
    except Exception as exc:
        logger.debug("Failed to send WebSocket message: %s", exc)
        return False


def is_websocket_origin_allowed(websocket: WebSocket, app: RefastApp) -> bool:
    """Validate a WebSocket upgrade's ``Origin`` header using the shared validator."""
    return validate_websocket_request_origin(websocket, app.allowed_origins)


async def check_websocket_handshake(websocket: WebSocket, app: RefastApp) -> bool:
    """Enforce Origin validation and optional ``ws_auth_hook`` before ``accept()``.

    Closes the WebSocket with code ``1008`` and returns ``False`` on rejection.
    """
    if not is_websocket_origin_allowed(websocket, app):
        logger.warning(
            "Rejected WebSocket connection from disallowed Origin: %r",
            websocket.headers.get("origin"),
        )
        await websocket.close(code=1008)
        return False

    if app.ws_auth_hook is not None:
        try:
            auth_result = app.ws_auth_hook(websocket)
            if inspect.isawaitable(auth_result):
                auth_result = await auth_result
        except Exception as exc:
            logger.warning("ws_auth_hook raised an exception: %s", exc)
            await websocket.close(code=1008)
            return False
        if not auth_result:
            logger.warning("WebSocket connection rejected by ws_auth_hook")
            await websocket.close(code=1008)
            return False

    return True


async def cancel_pending_tasks(pending_tasks: set[asyncio.Task[Any]]) -> None:
    """Cancel and await all tracked in-flight callback tasks."""
    if not pending_tasks:
        return
    tasks_to_cancel = list(pending_tasks)
    for task in tasks_to_cancel:
        task.cancel()
    await asyncio.gather(*tasks_to_cancel, return_exceptions=True)
    pending_tasks.clear()


async def run_websocket_message_loop(
    websocket: WebSocket,
    ctx: Context,
    app: RefastApp,
    *,
    is_active: Callable[[], bool],
    on_message: Callable[[Context, WebSocket, Any], Awaitable[None]],
    on_ping: Callable[[Context, WebSocket, Any], Awaitable[None]],
) -> None:
    """Run the per-connection WebSocket receive, validation, rate-limit, and dispatch loop."""
    max_concurrent = max(1, int(app.max_concurrent_callbacks))
    callback_sem = asyncio.Semaphore(max_concurrent)
    max_pending_tasks = max(max_concurrent * 4, 16)
    pending_tasks: set[asyncio.Task[Any]] = set()
    rate_limiter = _TokenBucket(
        capacity=getattr(app, "_ws_rate_limit_burst", _DEFAULT_WS_RATE_BURST),
        refill_rate=getattr(app, "_ws_rate_limit_rate", _DEFAULT_WS_RATE_PER_SEC),
    )

    async def _run_bounded_callback(msg: Any) -> None:
        async with callback_sem:
            if not is_active():
                return
            await on_message(ctx, websocket, msg)

    try:
        while True:
            raw_text = await websocket.receive_text()

            # Enforce maximum incoming WebSocket message size
            max_bytes = app.max_ws_message_bytes
            if max_bytes is not None and len(raw_text.encode("utf-8")) > max_bytes:
                logger.warning(
                    "WebSocket message exceeded max_ws_message_bytes (%d); closing",
                    max_bytes,
                )
                await websocket.close(code=1009)
                break

            try:
                data = json.loads(raw_text)
            except json.JSONDecodeError as exc:
                logger.warning("Malformed JSON over WebSocket: %s", exc)
                await safe_send_json(
                    websocket,
                    {
                        "type": "validation_error",
                        "message": "Invalid JSON message",
                    },
                )
                continue

            try:
                message = client_message_adapter.validate_python(data)
            except ValidationError as exc:
                logger.warning("WebSocket message validation failed: %s", exc)
                err_payload: dict[str, Any] = {
                    "type": "validation_error",
                    "message": "Invalid message payload",
                }
                if app.debug:
                    err_payload["details"] = exc.errors(include_url=False)
                await safe_send_json(websocket, err_payload)
                continue

            message_type = message.type

            # Handle heartbeat pings immediately without rate-limit penalty
            if message_type == "ping":
                await on_ping(ctx, websocket, message)
                continue

            # Handle store_sync immediately (response to resync_store) in the main
            # loop to avoid deadlock when a callback is awaiting store.sync()
            if message_type == "store_sync":
                ctx._load_store_from_browser(message.data)
                ctx._resolve_store_sync()
            elif message_type == "callback":
                if not rate_limiter.consume():
                    logger.warning("WebSocket callback rate limit exceeded")
                    await safe_send_json(
                        websocket,
                        {
                            "type": "toast",
                            "message": "Rate limit exceeded",
                            "description": "Too many requests; please slow down.",
                            "variant": "destructive",
                            "dismissible": True,
                            "invert": False,
                        },
                    )
                    continue
                if len(pending_tasks) >= max_pending_tasks:
                    logger.warning(
                        "WebSocket pending callback queue full (%d)",
                        len(pending_tasks),
                    )
                    await safe_send_json(
                        websocket,
                        {
                            "type": "toast",
                            "message": "Server busy",
                            "description": "Too many concurrent actions in progress.",
                            "variant": "destructive",
                            "dismissible": True,
                            "invert": False,
                        },
                    )
                    continue
                # Run callbacks in a bounded task so the main loop can keep
                # receiving messages (needed for store.sync())
                task = asyncio.create_task(_run_bounded_callback(message))
                pending_tasks.add(task)
                task.add_done_callback(pending_tasks.discard)
            else:
                await on_message(ctx, websocket, message)
    except WebSocketDisconnect:
        pass
    finally:
        await cancel_pending_tasks(pending_tasks)

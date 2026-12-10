"""One accepted WebSocket: inbound receive with idle timeout, outbound queue + sender task.

Only the sender task calls ``send_text`` and only the handler task (``ConnectionManager.serve``)
calls ``receive``/``close``, so the socket is never written from two places at once. Anyone
may call ``request_close``: it records the close code and wakes the handler, which sends the
close frame and cleans up in one place.
"""

import asyncio
import logging
from typing import Any

from fastapi import WebSocket
from starlette.types import Message
from starlette.websockets import WebSocketDisconnect

from app.settings import RealtimeConfig
from app.ws.codes import IDLE_TIMEOUT, INTERNAL_ERROR, SLOW_CONSUMER, Close
from app.ws.stats import RealtimeStats

logger = logging.getLogger(__name__)


class TokenBucket:
    """Inbound message budget: ``capacity`` burst, refilled at ``rate`` tokens per second."""

    __slots__ = ("capacity", "rate", "tokens", "updated")

    def __init__(self, capacity: float, rate: float, now: float) -> None:
        self.capacity = capacity
        self.rate = rate
        self.tokens = capacity
        self.updated = now

    def take(self, now: float) -> bool:
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
        self.updated = now
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False


class Connection:
    def __init__(
        self,
        ws: WebSocket,
        *,
        conn_id: int,
        route: str,
        ip: str,
        config: RealtimeConfig,
        stats: RealtimeStats,
    ) -> None:
        self.ws = ws
        self.id = conn_id
        self.route = route
        self.ip = ip
        self.state: dict[str, Any] = {}  # route-specific (campus: current building)
        self._config = config
        self._stats = stats
        self._loop = asyncio.get_running_loop()
        # a queued Close = "close after the messages queued before it" (send_then_close)
        self._queue: asyncio.Queue[str | Close] = asyncio.Queue(maxsize=config.send_queue_size)
        self._close_queued = False
        self._bucket = TokenBucket(config.rate_capacity, config.rate_refill_per_sec, self.now())
        self._wake: asyncio.Future[None] = self._loop.create_future()
        self._sender: asyncio.Task[None] | None = None
        self.last_recv = self.now()
        self.close_request: Close | None = None
        self.peer_closed = False

    def now(self) -> float:
        return self._loop.time()

    def start(self) -> None:
        self._sender = asyncio.create_task(self._send_loop(), name=f"rt-send-{self.id}")

    # --- outbound -------------------------------------------------------------------------
    def send(self, text: str) -> bool:
        """Queue one message. A full queue means the client is not reading: close it."""
        if self.closing or self._close_queued:
            return False
        try:
            self._queue.put_nowait(text)
        except asyncio.QueueFull:
            self._stats.send_overflow += 1
            self.request_close(SLOW_CONSUMER)
            return False
        return True

    def send_then_close(self, close: Close) -> None:
        """Close with ``close`` once every message queued so far is sent (golden bell
        ``ended`` → 1000). Later ``send`` calls are dropped."""
        if self.closing or self._close_queued:
            return
        self._close_queued = True
        try:
            self._queue.put_nowait(close)
        except asyncio.QueueFull:
            self.request_close(close)

    async def _send_loop(self) -> None:
        while True:
            text = await self._queue.get()
            if isinstance(text, Close):
                self.request_close(text)
                return
            try:
                async with asyncio.timeout(self._config.send_timeout_sec):
                    await self.ws.send_text(text)
            except TimeoutError:
                self.request_close(SLOW_CONSUMER)
                return
            except WebSocketDisconnect:
                self.mark_peer_closed()
                return
            except Exception:
                logger.exception("websocket send failed (route=%s)", self.route)
                self.request_close(INTERNAL_ERROR)
                return
            self._stats.messages_out += 1

    # --- closing --------------------------------------------------------------------------
    @property
    def closing(self) -> bool:
        return self.close_request is not None or self.peer_closed

    def request_close(self, close: Close) -> None:
        """Ask the handler to close with ``close`` (first request wins)."""
        if self.closing:
            return
        self.close_request = close
        self._wake_handler()

    def mark_peer_closed(self) -> None:
        self.peer_closed = True
        self._wake_handler()

    def _wake_handler(self) -> None:
        if not self._wake.done():
            self._wake.set_result(None)

    # --- inbound --------------------------------------------------------------------------
    def take_token(self) -> bool:
        return self._bucket.take(self.now())

    async def receive(self) -> Message | None:
        """Next ASGI message, or None once a close was requested (idle timeout included)."""
        if self.closing:
            return None
        remaining = self.last_recv + self._config.idle_timeout_sec - self.now()
        if remaining <= 0:
            self.request_close(IDLE_TIMEOUT)
            return None
        recv = asyncio.ensure_future(self.ws.receive())
        done, _ = await asyncio.wait(
            (recv, self._wake), timeout=remaining, return_when=asyncio.FIRST_COMPLETED
        )
        if recv in done:
            return recv.result()
        recv.cancel()
        await asyncio.gather(recv, return_exceptions=True)
        if not done:
            self.request_close(IDLE_TIMEOUT)
        return None

    async def finish(self) -> None:
        """Stop the sender and send the requested close frame (handler task only)."""
        if self._sender is not None:
            self._sender.cancel()
            await asyncio.gather(self._sender, return_exceptions=True)
        close = self.close_request
        if close is None or self.peer_closed:
            return
        try:
            async with asyncio.timeout(self._config.close_timeout_sec):
                await self.ws.close(close.code, close.reason)
        except Exception:
            # the peer vanished or never answered the close handshake; uvicorn drops the
            # transport once the handler returns
            logger.debug("close handshake did not finish (reason=%s)", close.reason)

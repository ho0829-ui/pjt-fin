"""Custom Daphne runner adding SIGTERM WS draining (503/1012) and slow-consumer 4503 (D42, D60).

Usage (drop-in replacement for `daphne`):
    python -m config.daphne_server --access-log /dev/null -b 0.0.0.0 -p 8000 config.asgi:application
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from autobahn.websocket.types import ConnectionDeny
from daphne.cli import CommandLineInterface
from daphne.server import Server
from daphne.ws_protocol import WebSocketProtocol
from django.conf import settings
from twisted.internet import defer, reactor
from twisted.python.failure import Failure

from apps.common.ws.backpressure import (
    SLOW_CONSUMER_ABORT_GRACE_SEC,
    SLOW_CONSUMER_WINDOW_SEC,
    SlowConsumerProducer,
)
from apps.common.ws.codes import CLOSE_NORMAL, is_valid_server_close_code
from apps.common.ws.runtime import ws_runtime

logger = logging.getLogger(__name__)

_MAX_CLOSE_REASON_BYTES = 123


def _encode_close_reason(reason: str | None) -> bytes | None:
    if not reason:
        return None
    raw = str(reason).encode("utf-8")
    if len(raw) <= _MAX_CLOSE_REASON_BYTES:
        return raw
    # Truncate cleanly on UTF-8 codepoint boundary
    trimmed = raw[:_MAX_CLOSE_REASON_BYTES]
    while trimmed and (trimmed[-1] & 0xC0) == 0x80:
        trimmed = trimmed[:-1]
    if trimmed and trimmed[-1] >= 0xC0:
        trimmed = trimmed[:-1]
    return trimmed


class DrainingWebSocketProtocol(WebSocketProtocol):
    """Daphne WebSocketProtocol with HTTP 503 drain denial, RFC 6455 close codes, and 4503."""

    _slow_producer: SlowConsumerProducer | None = None

    def onConnect(self, request: Any) -> Any:
        if ws_runtime.is_draining():
            raise ConnectionDeny(
                code=ConnectionDeny.SERVICE_UNAVAILABLE,
                reason="Server restarting",
            )
        return super().onConnect(request)

    def onOpen(self) -> None:
        super().onOpen()
        self._attach_backpressure_monitor()

    def _attach_backpressure_monitor(self) -> None:
        transport = getattr(self, "transport", None)
        if transport is None:
            return
        limit = int(getattr(settings, "RT_SEND_BUFFER_LIMIT_BYTES", 65536))
        # 테스트 전용 오버라이드 — config/settings 미정의가 의도(운영은 backpressure 기본 상수).
        threshold = float(
            getattr(settings, "RT_SLOW_CONSUMER_WINDOW_SEC", SLOW_CONSUMER_WINDOW_SEC)
        )
        grace = float(
            getattr(settings, "RT_SLOW_CONSUMER_ABORT_GRACE_SEC", SLOW_CONSUMER_ABORT_GRACE_SEC)
        )
        if hasattr(transport, "bufferSize"):
            transport.bufferSize = limit
        producer = SlowConsumerProducer(
            self,
            call_later=reactor.callLater,
            threshold_sec=threshold,
            abort_grace_sec=grace,
        )
        try:
            # Daphne's HTTP->WS upgrade ports the transport without unregistering the
            # superseded Twisted HTTPChannel producer; clear it via public API first.
            self.unregisterProducer()
            self.registerProducer(producer, streaming=True)
            self._slow_producer = producer
        except Exception as exc:
            logger.warning(
                "failed to register slow-consumer IPushProducer (%s)",
                type(exc).__name__,
            )

    def handle_reply(self, message: dict[str, Any]) -> None:
        if message.get("type") == "websocket.close" and self.state != self.STATE_CONNECTING:
            self.serverClose(
                code=message.get("code", None),
                reason=message.get("reason", None),
            )
            return
        super().handle_reply(message)

    def serverClose(self, code: int | None = None, reason: str | None = None) -> None:
        """Send RFC 6455 close frame (supports 1009, 1011, 1012 and 4xxx with reason)."""
        close_code = CLOSE_NORMAL if code is None else int(code)
        if not is_valid_server_close_code(close_code):
            close_code = CLOSE_NORMAL
        reason_utf8 = _encode_close_reason(reason)
        if self.state == self.STATE_OPEN:
            self.sendCloseFrame(code=close_code, reasonUtf8=reason_utf8, isReply=False)

    def onClose(self, wasClean: bool, code: int | None, reason: str | None) -> None:
        if self._slow_producer is not None:
            self._slow_producer.stopProducing()
            self._slow_producer = None
        if not hasattr(self, "server"):
            return
        super().onClose(wasClean, code, reason)


class DrainingServer(Server):
    """Daphne Server subclass installing DrainingWebSocketProtocol and draining before kill."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        orig_ready = self.ready_callable

        def _on_ready() -> None:
            self.ws_factory.protocol = DrainingWebSocketProtocol
            if callable(orig_ready):
                orig_ready()

        self.ready_callable = _on_ready

    def kill_all_applications(self) -> Any:
        """Drain active WebSockets (1012 + Redis cleanup) before cancelling ASGI tasks."""
        loop = asyncio.get_event_loop()
        drain_task = loop.create_task(ws_runtime.drain())
        drain_deferred = defer.Deferred.fromFuture(drain_task)

        def _after_drain(result: Any) -> Any:
            if isinstance(result, Failure):
                logger.warning(
                    "realtime draining failed (%s)",
                    type(result.value).__name__,
                )
            return super(DrainingServer, self).kill_all_applications()

        drain_deferred.addBoth(_after_drain)
        return drain_deferred


class DrainingCommandLineInterface(CommandLineInterface):
    """Drop-in Daphne CLI using DrainingServer."""

    server_class = DrainingServer


if __name__ == "__main__":
    DrainingCommandLineInterface.entrypoint()

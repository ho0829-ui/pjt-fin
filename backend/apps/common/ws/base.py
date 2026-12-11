"""Base Django Channels consumer enforcing common F-RT guards (04-api.md §3, D42, D60)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from channels.exceptions import StopConsumer
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings

from apps.common.client_ip import resolve_client_ip
from apps.common.ws.codes import (
    CLOSE_IDLE_TIMEOUT,
    CLOSE_INTERNAL_ERROR,
    CLOSE_NORMAL,
    CLOSE_RATE_LIMITED,
    CLOSE_SERVER_RESTART,
    IDLE_TIMEOUT,
    INTERNAL_ERROR,
    RATE_LIMITED,
    SERVER_RESTART,
    TOO_MANY_CONNECTIONS,
)
from apps.common.ws.protocol import (
    IDLE_TIMEOUT_SEC,
    MAX_INBOUND_BYTES,
    RATE_BURST,
    RATE_REFILL_PER_SEC,
    TokenBucket,
    WsProtocolError,
    decode_text_frame,
    encode_json_message,
    parse_json_message,
)
from apps.common.ws.runtime import ws_runtime

logger = logging.getLogger(__name__)


def client_ip_from_scope(scope: dict[str, Any]) -> str:
    """Resolve WebSocket client IP from ASGI scope honoring TRUSTED_PROXY_HOPS."""
    headers = scope.get("headers") or []
    xff: list[str] = []
    for key, val in headers:
        if key.lower() == b"x-forwarded-for":
            xff.append(val.decode("latin1"))
    peer = scope.get("client")
    peer_host = peer[0] if isinstance(peer, (tuple, list)) and peer else None
    hops = int(getattr(settings, "TRUSTED_PROXY_HOPS", 0))
    return resolve_client_ip(xff, peer_host, hops)


class GuardedWebsocketConsumer(AsyncWebsocketConsumer):
    """Shared guarded WebSocket consumer for campus presence and golden bell (D42, D60).

    Guards enforced automatically:
      - Draining fallback (accept + close 1012 when running without DrainingServer)
      - Process-wide per-IP connection cap (campus + goldenbell combined) -> 4429
      - Active connection registration for SIGTERM staggered draining
      - 75s idle watchdog -> 4408 (reset on valid inbound text frames)
      - Inbound binary/non-JSON/non-object/disallowed-type -> 4400, >1KiB -> 1009
      - Per-connection token bucket (burst 10, 2/s) -> 4429
      - Guaranteed idempotent cleanup on connect exception or disconnect
    """

    allowed_inbound_types: frozenset[str] = frozenset()
    max_inbound_bytes: int = MAX_INBOUND_BYTES
    rate_burst: float = RATE_BURST
    rate_refill_per_sec: float = RATE_REFILL_PER_SEC
    idle_timeout_sec: float = IDLE_TIMEOUT_SEC

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.closed: bool = False
        self._client_ip: str | None = None
        self._runtime_registered: bool = False
        self._bucket = TokenBucket(
            burst=self.rate_burst,
            refill_per_sec=self.rate_refill_per_sec,
        )
        self._idle_task: asyncio.Task[None] | None = None

    def _get_idle_timeout_sec(self) -> float:
        return float(self.idle_timeout_sec)

    async def send_payload(self, payload: dict[str, Any]) -> None:
        if self.closed:
            return
        await self.send(text_data=encode_json_message(payload))

    async def send_encoded(self, text: str) -> None:
        if self.closed:
            return
        await self.send(text_data=text)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> Any:
        """Guarantee idempotent cleanup even if the consumer terminates without disconnect()."""
        try:
            return await super().__call__(scope, receive, send)
        finally:
            await self._cleanup_all()

    async def close_with_reason(self, code: int, reason: str | None = None) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            await self.close(code=code, reason=reason)
            return
        except Exception:
            pass

        # Plain daphne/runserver (Autobahn sendClose) rejects non-1000/3xxx/4xxx codes such as
        # 1009/1011/1012. Fall back to 1000 (keeping reason), and always clean up on failure.
        if code != CLOSE_NORMAL:
            try:
                await self.close(code=CLOSE_NORMAL, reason=reason)
                return
            except Exception:
                pass
            try:
                await self.close(code=CLOSE_NORMAL)
                return
            except Exception:
                pass

        await self._cleanup_all()
        raise StopConsumer

    async def close_for_drain(
        self,
        *,
        code: int = CLOSE_SERVER_RESTART,
        reason: str = SERVER_RESTART.reason,
    ) -> None:
        with contextlib.suppress(StopConsumer):
            await self.close_with_reason(code, reason)

    def _reset_idle_timer(self) -> None:
        if self._idle_task is not None and not self._idle_task.done():
            self._idle_task.cancel()
        self._idle_task = asyncio.create_task(self._idle_watchdog())

    async def _idle_watchdog(self) -> None:
        try:
            await asyncio.sleep(self._get_idle_timeout_sec())
            if not self.closed:
                await self.close_with_reason(CLOSE_IDLE_TIMEOUT, IDLE_TIMEOUT.reason)
        except (asyncio.CancelledError, StopConsumer):
            return

    async def _cleanup_all(self) -> None:
        self.closed = True
        if self._idle_task is not None and not self._idle_task.done():
            self._idle_task.cancel()
            self._idle_task = None
        try:
            await self.on_cleanup()
        finally:
            if self._runtime_registered:
                ws_runtime.unregister_connection(self)
                self._runtime_registered = False
            if self._client_ip is not None:
                ws_runtime.release_ip_slot(self._client_ip)
                self._client_ip = None

    async def connect(self) -> None:
        await self.accept()

        # Fallback if invoked outside DrainingServer (which rejects handshake with HTTP 503).
        if ws_runtime.is_draining():
            await self.close_with_reason(CLOSE_SERVER_RESTART, SERVER_RESTART.reason)
            return

        client_ip = client_ip_from_scope(self.scope)
        if not ws_runtime.try_acquire_ip_slot(client_ip):
            await self.close_with_reason(CLOSE_RATE_LIMITED, TOO_MANY_CONNECTIONS.reason)
            return
        self._client_ip = client_ip

        ws_runtime.register_connection(self)
        self._runtime_registered = True

        ok = False
        try:
            admitted = await self.on_connect()
            if admitted and not self.closed:
                self._reset_idle_timer()
                ok = True
        except StopConsumer:
            raise
        except Exception as exc:
            logger.warning(
                "websocket connect failed path=%s (%s)",
                self.scope.get("path", ""),
                type(exc).__name__,
            )
            await self.close_with_reason(CLOSE_INTERNAL_ERROR, INTERNAL_ERROR.reason)
        finally:
            if not ok:
                await self._cleanup_all()

    async def disconnect(self, close_code: int) -> None:
        await self._cleanup_all()

    async def receive(
        self,
        text_data: str | None = None,
        bytes_data: bytes | None = None,
    ) -> None:
        if self.closed:
            return

        try:
            text = decode_text_frame(
                text_data,
                bytes_data,
                max_bytes=self.max_inbound_bytes,
            )
        except WsProtocolError as exc:
            await self.close_with_reason(exc.code, exc.reason)
            return

        self._reset_idle_timer()

        if not self._bucket.allow():
            await self.close_with_reason(CLOSE_RATE_LIMITED, RATE_LIMITED.reason)
            return

        try:
            payload = parse_json_message(text, self.allowed_inbound_types)
            await self.handle_message(payload)
        except StopConsumer:
            raise
        except WsProtocolError as exc:
            await self.close_with_reason(exc.code, exc.reason)
        except Exception as exc:
            logger.warning(
                "websocket message handler failed path=%s (%s)",
                self.scope.get("path", ""),
                type(exc).__name__,
            )
            await self.close_with_reason(CLOSE_INTERNAL_ERROR, INTERNAL_ERROR.reason)

    # --- Subclass hooks --------------------------------------------------------------------

    async def on_connect(self) -> bool:
        """Perform route-specific admission and initial sends; return True to keep open."""
        return True

    async def handle_message(self, payload: dict[str, Any]) -> None:
        """Handle a validated JSON message dict whose `type` is in `allowed_inbound_types`."""

    async def on_cleanup(self) -> None:
        """Route-specific idempotent cleanup called on failed connect or disconnect."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from typing import Any
from urllib.parse import parse_qs

from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings
from redis.exceptions import RedisError

from apps.common.client_ip import resolve_client_ip
from apps.common.redis import get_async_redis
from apps.goldenbell import messages as m
from apps.goldenbell import redis_lua as gb
from apps.goldenbell.hub import hub

logger = logging.getLogger(__name__)

IDLE_TIMEOUT_SEC = 75.0
RATE_BURST = 10.0
RATE_REFILL_PER_SEC = 2.0


class _TokenBucket:
    def __init__(self, burst: float = RATE_BURST, refill_per_sec: float = RATE_REFILL_PER_SEC):
        self._burst = burst
        self._refill = refill_per_sec
        self._tokens = burst
        self._last = time.monotonic()

    def allow(self) -> bool:
        now = time.monotonic()
        self._tokens = min(self._burst, self._tokens + (now - self._last) * self._refill)
        self._last = now
        if self._tokens < 1.0:
            return False
        self._tokens -= 1.0
        return True


def _client_ip_from_scope(scope: dict[str, Any]) -> str:
    headers = scope.get("headers") or []
    xff: list[str] = []
    for key, val in headers:
        if key.lower() == b"x-forwarded-for":
            xff.append(val.decode("latin1"))
    peer = scope.get("client")
    peer_host = peer[0] if isinstance(peer, (tuple, list)) and peer else None
    hops = int(getattr(settings, "TRUSTED_PROXY_HOPS", 0))
    return resolve_client_ip(xff, peer_host, hops)


class GoldenBellConsumer(AsyncWebsocketConsumer):
    """Django Channels WebSocket consumer for /ws/golden-bell/{event_id}/?ticket=... (D51, D59)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.event_id: int = 0
        self.participant_id: int | None = None
        self.role: str = gb.Role.PLAYER
        self.seen: tuple[int, int] | None = None
        self.closed: bool = False
        self.sync_lock: asyncio.Lock = asyncio.Lock()
        self._client_ip: str | None = None
        self._registered: bool = False
        self._group_joined: bool = False
        self._bucket = _TokenBucket()
        self._idle_task: asyncio.Task[None] | None = None

    @property
    def is_host(self) -> bool:
        return self.role == gb.Role.HOST

    async def send_payload(self, payload: dict[str, Any]) -> None:
        if self.closed:
            return
        await self.send(text_data=gb.dump_json(payload))

    def _reset_idle_timer(self) -> None:
        if self._idle_task is not None and not self._idle_task.done():
            self._idle_task.cancel()
        self._idle_task = asyncio.create_task(self._idle_watchdog())

    async def _idle_watchdog(self) -> None:
        try:
            await asyncio.sleep(IDLE_TIMEOUT_SEC)
            if not self.closed:
                self.closed = True
                await self.close(code=m.CLOSE_IDLE_TIMEOUT)
        except asyncio.CancelledError:
            return

    async def _cleanup_resources(self) -> None:
        self.closed = True
        if self._idle_task is not None and not self._idle_task.done():
            self._idle_task.cancel()
            self._idle_task = None
        if self._registered:
            hub.unregister(self.event_id, self)
            self._registered = False
        if self._group_joined and self.channel_layer is not None:
            with contextlib.suppress(Exception):
                await self.channel_layer.group_discard(
                    gb.group_name(self.event_id),
                    self.channel_name,
                )
            self._group_joined = False
        if self._client_ip is not None:
            hub.release_ip_slot(self._client_ip)
            self._client_ip = None

    async def connect(self) -> None:
        await self.accept()

        client_ip = _client_ip_from_scope(self.scope)
        if not hub.try_acquire_ip_slot(client_ip):
            self.closed = True
            await self.close(code=m.CLOSE_RATE_LIMITED)
            return
        self._client_ip = client_ip

        ok = False
        try:
            raw_event_id = self.scope.get("url_route", {}).get("kwargs", {}).get("event_id")
            event_id = m.parse_event_id(raw_event_id)
            if event_id is None:
                await self.close(code=m.CLOSE_FORBIDDEN)
                return

            query_bytes = self.scope.get("query_string", b"")
            query = parse_qs(query_bytes.decode("latin1"))
            tickets = query.get("ticket", [])
            raw_ticket = tickets[0] if len(tickets) == 1 else ""
            if not raw_ticket or len(raw_ticket) > m.MAX_TICKET_LEN:
                await self.close(code=m.CLOSE_INVALID_TICKET)
                return

            client = get_async_redis()
            stored = await client.getdel(gb.ticket_key(raw_ticket))
            if not stored:
                await self.close(code=m.CLOSE_INVALID_TICKET)
                return

            try:
                ticket = gb.GbTicket.decode(stored)
            except ValueError:
                await self.close(code=m.CLOSE_INVALID_TICKET)
                return

            if ticket.event_id != event_id:
                await self.close(code=m.CLOSE_FORBIDDEN)
                return

            self.event_id = event_id
            self.participant_id = ticket.participant_id
            self.role = ticket.role

            # Subscribe to Channels group BEFORE initial state read so no transition is missed.
            if self.channel_layer is not None:
                await self.channel_layer.group_add(gb.group_name(self.event_id), self.channel_name)
                self._group_joined = True

            hub.register(self.event_id, self)
            self._registered = True
            self._reset_idle_timer()

            await hub.sync_connection(self)
            ok = not self.closed
        except Exception as exc:
            logger.warning(
                "golden bell connect failed event=%s (%s)",
                self.event_id,
                type(exc).__name__,
            )
            with contextlib.suppress(Exception):
                await self.close(code=m.CLOSE_INTERNAL_ERROR)
        finally:
            if not ok:
                await self._cleanup_resources()

    async def disconnect(self, close_code: int) -> None:
        await self._cleanup_resources()

    async def gb_signal(self, event: dict[str, Any]) -> None:
        """Channels group handler woken by start/next/reveal/end (D59)."""
        if self.closed:
            return
        try:
            await hub.sync_connection(self)
        except (RedisError, OSError) as exc:
            logger.warning(
                "golden bell signal sync failed event=%s (%s)",
                self.event_id,
                type(exc).__name__,
            )

    async def receive(
        self,
        text_data: str | None = None,
        bytes_data: bytes | None = None,
    ) -> None:
        if self.closed:
            return
        if bytes_data is not None or text_data is None:
            self.closed = True
            await self.close(code=m.CLOSE_BAD_MESSAGE)
            return
        if len(text_data.encode("utf-8")) > m.MAX_INBOUND_BYTES:
            self.closed = True
            await self.close(code=m.CLOSE_MESSAGE_TOO_BIG)
            return

        self._reset_idle_timer()

        if not self._bucket.allow():
            self.closed = True
            await self.close(code=m.CLOSE_RATE_LIMITED)
            return

        try:
            payload = json.loads(text_data)
        except ValueError:
            self.closed = True
            await self.close(code=m.CLOSE_BAD_MESSAGE)
            return

        if not isinstance(payload, dict):
            self.closed = True
            await self.close(code=m.CLOSE_BAD_MESSAGE)
            return

        msg_type = payload.get("type")
        if msg_type not in m.INBOUND_TYPES:
            self.closed = True
            await self.close(code=m.CLOSE_BAD_MESSAGE)
            return

        if msg_type == "ping":
            await self.send_payload(m.pong_payload())
            return

        # msg_type == "answer"
        try:
            answer = m.parse_answer(payload)
        except m.WsProtocolError as exc:
            self.closed = True
            await self.close(code=exc.code)
            return

        if self.is_host or self.participant_id is None:
            await self.send_payload(m.rejected_payload(answer, "not_player"))
            return

        started = time.monotonic()
        try:
            client = get_async_redis()
            scripts = gb.GbScripts.register(client)
            k = gb.GbKeys(self.event_id)
            res = await scripts.answer(
                keys=[
                    k.state,
                    k.alive,
                    k.answered(answer.seq),
                    k.correct(answer.seq),
                    k.dist(answer.seq),
                    k.ans(answer.seq),
                    k.answer_key,
                ],
                args=[
                    str(self.participant_id),
                    str(answer.seq),
                    str(answer.answer),
                    answer.canonical_id,
                ],
            )
        except (RedisError, OSError) as exc:
            logger.warning(
                "golden bell answer lua failed event=%s (%s)",
                self.event_id,
                type(exc).__name__,
            )
            self.closed = True
            await self.close(code=m.CLOSE_INTERNAL_ERROR)
            return

        outcome = res[0]
        if outcome == "ack":
            is_new = int(res[1]) == 1
            if is_new:
                hub.record_answer(self.event_id, (time.monotonic() - started) * 1000.0)
            await self.send_payload(m.ack_payload(answer))
        else:
            reason = str(res[1])
            await self.send_payload(m.rejected_payload(answer, reason))

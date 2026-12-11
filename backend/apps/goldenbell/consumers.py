from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import Any
from urllib.parse import parse_qs

from redis.exceptions import RedisError

from apps.common.redis import get_async_redis
from apps.common.ws.base import GuardedWebsocketConsumer, client_ip_from_scope
from apps.common.ws.codes import (
    CLOSE_FORBIDDEN,
    CLOSE_INTERNAL_ERROR,
    CLOSE_INVALID_TICKET,
    FORBIDDEN,
    INTERNAL_ERROR,
    INVALID_TICKET,
)
from apps.common.ws.protocol import (
    IDLE_TIMEOUT_SEC as _DEFAULT_IDLE_TIMEOUT_SEC,
)
from apps.common.ws.protocol import (
    RATE_BURST,
    RATE_REFILL_PER_SEC,
    TokenBucket,
)
from apps.goldenbell import messages as m
from apps.goldenbell import redis_lua as gb
from apps.goldenbell.hub import hub

logger = logging.getLogger(__name__)

# Re-exported module-level constants for test/backwards compatibility
IDLE_TIMEOUT_SEC = _DEFAULT_IDLE_TIMEOUT_SEC
_TokenBucket = TokenBucket
_client_ip_from_scope = client_ip_from_scope


class GoldenBellConsumer(GuardedWebsocketConsumer):
    """Django Channels WebSocket consumer for /ws/golden-bell/{event_id}/?ticket=... (D51, D59)."""

    allowed_inbound_types = m.INBOUND_TYPES
    rate_burst = RATE_BURST
    rate_refill_per_sec = RATE_REFILL_PER_SEC

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.event_id: int = 0
        self.participant_id: int | None = None
        self.role: str = gb.Role.PLAYER
        self.seen: tuple[int, int] | None = None
        self.sync_lock: asyncio.Lock = asyncio.Lock()
        self._registered: bool = False
        self._group_joined: bool = False

    def _get_idle_timeout_sec(self) -> float:
        return float(IDLE_TIMEOUT_SEC)

    @property
    def is_host(self) -> bool:
        return self.role == gb.Role.HOST

    async def on_connect(self) -> bool:
        raw_event_id = self.scope.get("url_route", {}).get("kwargs", {}).get("event_id")
        event_id = m.parse_event_id(raw_event_id)
        if event_id is None:
            await self.close_with_reason(CLOSE_FORBIDDEN, FORBIDDEN.reason)
            return False

        query_bytes = self.scope.get("query_string", b"")
        query = parse_qs(query_bytes.decode("latin1"))
        tickets = query.get("ticket", [])
        raw_ticket = tickets[0] if len(tickets) == 1 else ""
        if not raw_ticket or len(raw_ticket) > m.MAX_TICKET_LEN:
            await self.close_with_reason(CLOSE_INVALID_TICKET, INVALID_TICKET.reason)
            return False

        client = get_async_redis()
        stored = await client.getdel(gb.ticket_key(raw_ticket))
        if not stored:
            await self.close_with_reason(CLOSE_INVALID_TICKET, INVALID_TICKET.reason)
            return False

        try:
            ticket = gb.GbTicket.decode(stored)
        except ValueError:
            await self.close_with_reason(CLOSE_INVALID_TICKET, INVALID_TICKET.reason)
            return False

        if ticket.event_id != event_id:
            await self.close_with_reason(CLOSE_FORBIDDEN, FORBIDDEN.reason)
            return False

        self.event_id = event_id
        self.participant_id = ticket.participant_id
        self.role = ticket.role

        # Subscribe to Channels group BEFORE initial state read so no transition is missed.
        if self.channel_layer is not None:
            await self.channel_layer.group_add(gb.group_name(self.event_id), self.channel_name)
            self._group_joined = True

        hub.register(self.event_id, self)
        self._registered = True

        await hub.sync_connection(self)
        return not self.closed

    async def on_cleanup(self) -> None:
        if self._registered:
            hub.unregister(self.event_id, self)
            self._registered = False
        if self._group_joined and self.channel_layer is not None:
            self._group_joined = False
            with contextlib.suppress(Exception):
                await asyncio.wait_for(
                    self.channel_layer.group_discard(
                        gb.group_name(self.event_id),
                        self.channel_name,
                    ),
                    timeout=1.0,
                )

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

    async def handle_message(self, payload: dict[str, Any]) -> None:
        msg_type = payload["type"]
        if msg_type == "ping":
            await self.send_payload(m.pong_payload())
            return

        # msg_type == "answer"
        answer = m.parse_answer(payload)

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
            await self.close_with_reason(CLOSE_INTERNAL_ERROR, INTERNAL_ERROR.reason)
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

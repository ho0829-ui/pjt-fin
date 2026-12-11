from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import time
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings

from apps.common.redis import get_async_redis
from apps.common.ws.runtime import ws_runtime
from apps.goldenbell import messages as m
from apps.goldenbell import redis_lua as gb

logger = logging.getLogger(__name__)

LATENCY_WINDOW_SEC = 10.0
TICK_INTERVAL_SEC = 1.0


def p95(values: Iterable[float]) -> int:
    ordered = sorted(values)
    if not ordered:
        return 0
    return int(round(ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]))


def _seq_or_none(raw: str | None) -> int | None:
    return int(raw) if raw is not None and raw.isascii() and raw.isdigit() else None


@dataclass
class _EventCounters:
    accepted: int = 0
    latencies: deque[tuple[float, float]] = field(default_factory=deque)
    last_tick: float | None = None


@dataclass(frozen=True)
class EventView:
    now_ms: int
    alive: int
    participants: int
    top: list[dict[str, Any]]
    me: m.Me | None


class GoldenBellHub:
    """Process-local registry of Golden Bell WebSocket connections and 1s stats loops (D34, D59)."""

    def __init__(
        self,
        instance_id: str | None = None,
        *,
        use_shared_runtime: bool = False,
    ) -> None:
        self._explicit_instance_id = instance_id
        self._use_shared_runtime = use_shared_runtime
        self._events: dict[int, set[Any]] = {}
        self._ip_counts: dict[str, int] = ws_runtime._ip_counts if use_shared_runtime else {}
        self._counters: dict[int, _EventCounters] = {}
        self._totals: dict[int, tuple[dict[str, int], int]] = {}
        self._tick_tasks: dict[int, asyncio.Task[None]] = {}
        self._published_events: set[int] = set()

    @property
    def instance_id(self) -> str:
        return self._explicit_instance_id or ws_runtime.instance_id

    def try_acquire_ip_slot(self, client_ip: str) -> bool:
        if self._use_shared_runtime:
            return ws_runtime.try_acquire_ip_slot(client_ip)
        limit = int(getattr(settings, "RT_MAX_CONNECTIONS_PER_IP", 200))
        if limit <= 0:
            self._ip_counts[client_ip] = self._ip_counts.get(client_ip, 0) + 1
            return True
        current = self._ip_counts.get(client_ip, 0)
        if current >= limit:
            return False
        self._ip_counts[client_ip] = current + 1
        return True

    def release_ip_slot(self, client_ip: str) -> None:
        if self._use_shared_runtime:
            ws_runtime.release_ip_slot(client_ip)
            return
        current = self._ip_counts.get(client_ip, 0)
        if current <= 1:
            self._ip_counts.pop(client_ip, None)
        else:
            self._ip_counts[client_ip] = current - 1

    def register(self, event_id: int, consumer: Any) -> None:
        conns = self._events.setdefault(event_id, set())
        conns.add(consumer)
        task = self._tick_tasks.get(event_id)
        if task is None or task.done():
            self._tick_tasks[event_id] = asyncio.create_task(
                self._tick_loop(event_id),
                name=f"gb-tick-{event_id}",
            )

    def unregister(self, event_id: int, consumer: Any) -> None:
        conns = self._events.get(event_id)
        if conns is not None:
            conns.discard(consumer)
            if not conns:
                self._events.pop(event_id, None)
                self._counters.pop(event_id, None)
                self._totals.pop(event_id, None)
                task = self._tick_tasks.pop(event_id, None)
                if task is not None and not task.done():
                    task.cancel()

    def record_answer(self, event_id: int, latency_ms: float) -> None:
        counters = self._counters.setdefault(event_id, _EventCounters())
        counters.accepted += 1
        counters.latencies.append((time.monotonic(), latency_ms))

    def online_estimate(self, event_id: int) -> int:
        cached = self._totals.get(event_id)
        if cached is not None:
            return int(cached[0].get("online", 0))
        conns = self._events.get(event_id, ())
        return sum(1 for c in conns if not c.is_host)

    async def fetch_view(
        self,
        event_id: int,
        state: gb.GbState,
        participant_id: int | None,
    ) -> EventView:
        client = get_async_redis()
        k = gb.GbKeys(event_id)
        now_ms = await gb.async_redis_time_ms(client)

        async with client.pipeline(transaction=False) as pipe:
            pipe.scard(k.alive)
            pipe.zcard(k.board)
            pipe.zrevrange(k.board, 0, m.TOP_N - 1, withscores=True)
            if participant_id is not None:
                pid_s = str(participant_id)
                pipe.hget(k.nick, pid_s)
                pipe.sismember(k.alive, pid_s)
                pipe.zscore(k.board, pid_s)
                pipe.hget(k.eliminated, pid_s)
                if state.seq >= 1:
                    pipe.hget(k.answered(state.seq), pid_s)
            res = await pipe.execute()

        alive_count = int(res[0])
        participants = int(res[1])
        top_raw: list[tuple[str, float]] = list(res[2])

        me: m.Me | None = None
        nick_keys = [member for member, _z in top_raw]

        async with client.pipeline(transaction=False) as pipe:
            if nick_keys:
                pipe.hmget(k.nick, nick_keys)
            if participant_id is not None:
                z = float(res[5] or 0)
                pipe.zcount(k.board, f"({z!r}", "+inf")
            res2 = await pipe.execute()

        idx2 = 0
        if nick_keys:
            nicks = list(res2[idx2])
            idx2 += 1
        else:
            nicks = []
        top = m.top_entries(top_raw, nicks)

        if participant_id is not None:
            nickname = res[3]
            is_alive = bool(res[4])
            z = float(res[5] or 0)
            elim_seq = _seq_or_none(res[6])
            answered = bool(res[7] is not None) if state.seq >= 1 else False
            rank = 1 + int(res2[idx2])
            me = m.Me(
                participant_id=participant_id,
                nickname=nickname,
                alive=is_alive,
                z=z,
                rank=rank,
                answered=answered,
                eliminated_seq=elim_seq,
            )

        return EventView(
            now_ms=now_ms,
            alive=alive_count,
            participants=participants,
            top=top,
            me=me,
        )

    async def sync_connection(self, consumer: Any) -> None:
        """Bring a single WebSocket consumer up to date with Redis gb:{id}:state."""
        if consumer.closed:
            return
        async with consumer.sync_lock:
            if consumer.closed:
                return
            client = get_async_redis()
            state = await gb.async_read_state(client, consumer.event_id)
            if state is None:
                return
            target = m.version(state)
            prev = consumer.seen
            if prev == target:
                return

            view = await self.fetch_view(consumer.event_id, state, consumer.participant_id)
            online = self.online_estimate(consumer.event_id)

            # Determine incremental vs full resync
            is_initial = prev is None
            is_next_question = (
                prev is not None
                and state.phase == gb.Phase.QUESTION
                and target == (prev[0] + 1, m.STEP_QUESTION)
            )
            is_same_seq_reveal = (
                prev is not None
                and state.phase == gb.Phase.REVEAL
                and prev[0] == state.seq
                and prev[1] == m.STEP_QUESTION
            )
            is_ended = state.phase == gb.Phase.ENDED

            if is_ended:
                if is_initial:
                    await consumer.send_payload(
                        m.state_payload(
                            state,
                            event_id=consumer.event_id,
                            now_ms=view.now_ms,
                            online=online,
                            alive=view.alive,
                            role=consumer.role,
                            me=view.me,
                        )
                    )
                    if state.seq >= 1:
                        await consumer.send_payload(
                            m.board_payload(view.top, view.participants, view.me)
                        )
                await consumer.send_payload(m.ended_payload(view.participants, view.me))
                consumer.seen = target
                consumer.closed = True
                await consumer.close(code=m.CLOSE_NORMAL)
                return

            if is_next_question:
                q_msg = m.question_payload(state)
                if q_msg is not None:
                    await consumer.send_payload(q_msg)
                consumer.seen = target
                return

            if is_same_seq_reveal:
                r_msg = m.reveal_payload(state)
                if r_msg is not None:
                    await consumer.send_payload(r_msg)
                if view.me is not None and view.me.eliminated_seq == state.seq:
                    await consumer.send_payload(m.eliminated_payload(state.seq))
                await consumer.send_payload(m.board_payload(view.top, view.participants, view.me))
                consumer.seen = target
                return

            # Initial connect or missed step: full state resync in canonical order.
            await consumer.send_payload(
                m.state_payload(
                    state,
                    event_id=consumer.event_id,
                    now_ms=view.now_ms,
                    online=online,
                    alive=view.alive,
                    role=consumer.role,
                    me=view.me,
                )
            )
            if state.phase == gb.Phase.QUESTION:
                q_msg = m.question_payload(state)
                if q_msg is not None:
                    await consumer.send_payload(q_msg)
                if state.seq >= 1:
                    await consumer.send_payload(
                        m.board_payload(view.top, view.participants, view.me)
                    )
            elif state.phase == gb.Phase.REVEAL:
                r_msg = m.reveal_payload(state)
                if r_msg is not None:
                    await consumer.send_payload(r_msg)
                if view.me is not None and view.me.eliminated_seq == state.seq:
                    await consumer.send_payload(m.eliminated_payload(state.seq))
                await consumer.send_payload(m.board_payload(view.top, view.participants, view.me))

            consumer.seen = target

    # --- Per-event 1-second stats & self-heal loop (D34, D59) -------------------------------

    async def _tick_loop(self, event_id: int) -> None:
        try:
            while event_id in self._events:
                await asyncio.sleep(TICK_INTERVAL_SEC)
                conns = [c for c in list(self._events.get(event_id, ())) if not c.closed]
                if not conns:
                    return
                try:
                    await self.tick_event(event_id, conns)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning(
                        "golden bell tick failed event=%s (%s)",
                        event_id,
                        type(exc).__name__,
                    )
        except asyncio.CancelledError:
            return

    async def tick_event(self, event_id: int, conns: list[Any] | None = None) -> dict[str, Any]:
        """Run one 1-second per-server stats aggregation and host_stats push (callable in tests)."""
        active_conns = (
            conns
            if conns is not None
            else [c for c in list(self._events.get(event_id, ())) if not c.closed]
        )
        client = get_async_redis()
        scripts = gb.GbScripts.register(client)
        k = gb.GbKeys(event_id)

        counters = self._counters.setdefault(event_id, _EventCounters())
        now_mono = time.monotonic()
        elapsed = now_mono - counters.last_tick if counters.last_tick is not None else 0.0
        per_sec = round(counters.accepted / elapsed) if elapsed > 0 else counters.accepted
        counters.accepted = 0
        counters.last_tick = now_mono
        while counters.latencies and counters.latencies[0][0] < now_mono - LATENCY_WINDOW_SEC:
            counters.latencies.popleft()

        local_online = sum(1 for c in active_conns if not c.is_host)
        self._published_events.add(event_id)
        members = await scripts.stats(
            keys=[k.instances, k.stats(self.instance_id)],
            args=[
                self.instance_id,
                str(gb.STATS_TTL_MS),
                str(gb.INSTANCE_WINDOW_MS),
                str(local_online),
                str(per_sec),
                str(p95(ms for _at, ms in counters.latencies)),
            ],
        )

        async with client.pipeline(transaction=False) as pipe:
            pipe.hgetall(k.state)
            for member in members:
                pipe.hgetall(k.stats(member))
            res = await pipe.execute()

        totals = gb.sum_instance_stats(res[1:])
        servers = len(members)
        self._totals[event_id] = (totals, servers)
        state = gb.GbState.from_hash(res[0])
        if state is None:
            return {"totals": totals, "servers": servers}

        current = m.version(state)
        for conn in active_conns:
            if conn.seen != current:
                with contextlib.suppress(Exception):
                    await self.sync_connection(conn)

        hosts = [c for c in active_conns if c.is_host and not c.closed]
        if hosts:
            await self._send_host_stats(event_id, state, hosts, totals, servers)
        return {"totals": totals, "servers": servers}

    async def _send_host_stats(
        self,
        event_id: int,
        state: gb.GbState,
        hosts: list[Any],
        totals: dict[str, int],
        servers: int,
    ) -> None:
        client = get_async_redis()
        k = gb.GbKeys(event_id)
        async with client.pipeline(transaction=False) as pipe:
            pipe.scard(k.alive)
            pipe.zcard(k.board)
            pipe.zrevrange(k.board, 0, m.TOP_N - 1, withscores=True)
            if state.seq >= 1:
                pipe.hlen(k.answered(state.seq))
                pipe.hgetall(k.dist(state.seq))
            res = await pipe.execute()

        top_raw: list[tuple[str, float]] = list(res[2])
        nicks = list(await client.hmget(k.nick, [m_ for m_, _z in top_raw])) if top_raw else []
        stats_msg = m.host_stats_payload(
            state,
            answered=int(res[3]) if state.seq >= 1 else 0,
            alive=int(res[0]),
            distribution=gb.distribution_of(res[4], state.choice_count) if state.seq >= 1 else [],
            totals=totals,
            servers=servers,
        )
        board_msg = m.board_payload(m.top_entries(top_raw, nicks), int(res[1]), None)
        for host in hosts:
            if not host.closed:
                await host.send_payload(stats_msg)
                await host.send_payload(board_msg)

    async def remove_self_all(self) -> None:
        """Remove this instance's stats & ZSET member for every tracked event (D42, D60)."""
        event_ids = list(self._published_events | set(self._events.keys()))
        self._published_events.clear()
        if not event_ids:
            return
        try:
            client = get_async_redis()
            async with client.pipeline(transaction=False) as pipe:
                for event_id in event_ids:
                    k = gb.GbKeys(event_id)
                    pipe.zrem(k.instances, self.instance_id)
                    pipe.delete(k.stats(self.instance_id))
                await pipe.execute()
        except Exception as exc:
            logger.warning(
                "golden bell remove_self_all failed (%s)",
                type(exc).__name__,
            )


hub = GoldenBellHub(use_shared_runtime=True)
ws_runtime.register_drain_hook(hub.remove_self_all)

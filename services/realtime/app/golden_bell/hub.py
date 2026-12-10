"""Golden bell on one Realtime server: tickets, answers, fan-out, per-server stats.

State lives in Redis only (``gb:{id}:*``); this server keeps its connections and, per
connection, the version ``(seq, step)`` it has shown (``messages.version``).

- Admission: ``GETDEL gb:ticket:{ticket}`` (missing / malformed → 4401, other event → 4403),
  then — under the event lock — the initial order ``state`` → ``question`` → ``reveal`` →
  ``board`` → (``ended`` + 1000).
- Fan-out: one Pub/Sub subscription to ``gb:*:broadcast`` (dedicated client, no socket
  timeout). A signal only wakes ``sync_event``, which reads ``gb:{id}:state`` and brings every
  connection whose version differs up to date (next question → ``question``; reveal →
  ``reveal`` + ``eliminated`` + ``board``; ended → ``ended`` + close; anything else → full
  resync). Lost, duplicated or reordered signals are harmless: the 1-second tick compares
  versions again and resyncs stale connections.
- Tick (1 s): ``gb:{id}:stats:{me}`` + ``gb:{id}:instances`` (one Lua, Redis TIME), the sum
  over servers seen in the last 10 s, ``host_stats`` + ``board`` to hosts.
- No timers: ``closed`` is computed from ``deadline_ts`` and Redis TIME when a ``state`` is
  built; the answer Lua decides the deadline.
"""

import asyncio
import contextlib
import logging
import math
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from redis.asyncio import Redis

from app.golden_bell import messages as m
from app.settings import RealtimeConfig
from app.ws.connection import Connection
from campus_common import golden_bell as gb

logger = logging.getLogger(__name__)

CHUNK = 1_000  # participants per HMGET / SMISMEMBER / ZMSCORE
LATENCY_WINDOW_SEC = 10.0  # p95 of receive → ack over this window
LISTEN_BACKOFF_START_SEC = 0.5
LISTEN_BACKOFF_MAX_SEC = 5.0
LISTEN_POLL_SEC = 1.0


@dataclass
class GbSession:
    event_id: int
    participant_id: int | None
    role: str
    seen: tuple[int, int] | None = None

    @property
    def is_host(self) -> bool:
        return self.role == gb.Role.HOST


def session(conn: Connection) -> GbSession:
    return conn.state["gb"]


@dataclass
class _Counters:
    accepted: int = 0  # new answers since the last tick
    latencies: deque[tuple[float, float]] = field(default_factory=deque)  # (at, ms)
    last_tick: float | None = None


@dataclass
class View:
    """What a sync needs from Redis, read in two pipelines."""

    now_ms: int
    alive: int
    participants: int
    top: list[dict[str, Any]]
    me: dict[int, m.Me]


def p95(values: Iterable[float]) -> int:
    ordered = sorted(values)
    if not ordered:
        return 0
    return int(round(ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]))


def _chunks(items: list[int]) -> list[list[int]]:
    return [items[i : i + CHUNK] for i in range(0, len(items), CHUNK)]


def _seq_or_none(raw: str | None) -> int | None:
    return int(raw) if raw is not None and raw.isascii() and raw.isdigit() else None


class GoldenBellHub:
    def __init__(self, *, instance_id: str, config: RealtimeConfig, redis_url: str) -> None:
        self.instance_id = instance_id
        self._config = config
        self._redis_url = redis_url
        self.redis: Redis | None = None
        self._scripts: gb.GbScripts | None = None
        self.events: dict[int, set[Connection]] = {}
        self._locks: dict[int, asyncio.Lock] = {}
        self._sync_tasks: dict[int, asyncio.Task[None]] = {}
        self._dirty: set[int] = set()
        self._counters: dict[int, _Counters] = {}
        self._totals: dict[int, tuple[dict[str, int], int]] = {}  # last tick: (sum, servers)
        self._listener: asyncio.Task[None] | None = None
        self.subscribed = asyncio.Event()

    # --- lifecycle --------------------------------------------------------------------------

    def bind(self, redis: Redis) -> None:
        self.redis = redis
        self._scripts = gb.GbScripts.register(redis)

    def start(self) -> None:
        self._listener = asyncio.create_task(self._listen(), name="rt-gb-broadcast")

    async def stop(self) -> None:
        tasks = [t for t in (self._listener, *self._sync_tasks.values()) if t is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._listener = None
        self._sync_tasks.clear()

    @property
    def _redis(self) -> Redis:
        assert self.redis is not None, "GoldenBellHub.bind() was not called"
        return self.redis

    @property
    def scripts(self) -> gb.GbScripts:
        assert self._scripts is not None, "GoldenBellHub.bind() was not called"
        return self._scripts

    def _lock(self, event_id: int) -> asyncio.Lock:
        return self._locks.setdefault(event_id, asyncio.Lock())

    # --- admission --------------------------------------------------------------------------

    async def admit(self, conn: Connection, raw_event_id: str, ticket: str | None) -> None:
        """Check the ticket (one use) and send the initial messages; closes on failure."""
        if not ticket or len(ticket) > m.MAX_TICKET_LEN:
            conn.request_close(m.INVALID_TICKET)
            return
        raw = await self._redis.getdel(gb.ticket_key(ticket))
        if raw is None:
            conn.request_close(m.INVALID_TICKET)
            return
        try:
            parsed = gb.GbTicket.decode(raw)
        except (ValueError, TypeError):
            conn.request_close(m.INVALID_TICKET)
            return
        if m.parse_event_id(raw_event_id) != parsed.event_id:
            conn.request_close(m.FORBIDDEN)
            return
        s = GbSession(parsed.event_id, parsed.participant_id, parsed.role)
        conn.state["gb"] = s
        async with self._lock(s.event_id):
            state = await gb.read_state(self._redis, s.event_id)
            if state is None:  # keys gone (never started / expired): nothing to join
                conn.request_close(m.FORBIDDEN)
                return
            pids = [] if s.participant_id is None else [s.participant_id]
            view = await self._view(s.event_id, state, pids)
            self._send_full(conn, s, state, view)
            s.seen = m.version(state)
            if state.phase != gb.Phase.ENDED and not conn.closing:
                self.events.setdefault(s.event_id, set()).add(conn)

    def remove(self, conn: Connection) -> None:
        s: GbSession | None = conn.state.get("gb")
        if s is None:
            return
        conns = self.events.get(s.event_id)
        if conns is None:
            return
        conns.discard(conn)
        if not conns:
            del self.events[s.event_id]
            self._counters.pop(s.event_id, None)
            self._totals.pop(s.event_id, None)

    # --- inbound ----------------------------------------------------------------------------

    async def on_message(self, conn: Connection, data: dict[str, Any]) -> None:
        if data["type"] == "ping":
            conn.send(m.pong_message())
            return
        received = conn.now()
        answer = m.parse_answer(data)  # format errors → 4400
        s = session(conn)
        if s.is_host or s.participant_id is None:
            conn.send(m.rejected_message(answer, "not_player"))
            return
        # an absurd seq is never the current one: let the Lua refuse it on a harmless key
        lua_seq = answer.seq if 0 <= answer.seq <= m.MAX_SEQ else 0
        k = gb.GbKeys(s.event_id)
        result = await self.scripts.answer(
            keys=[k.state, k.alive, k.answered(lua_seq), k.answers, k.dist(lua_seq)],
            args=[s.participant_id, lua_seq, answer.answer, answer.canonical_id, self.instance_id],
        )
        if result[0] != "ack":
            conn.send(m.rejected_message(answer, str(result[1])))
            return
        conn.send(m.ack_message(answer))
        if int(result[1]) == 1:
            counters = self._counters.setdefault(s.event_id, _Counters())
            counters.accepted += 1
            now = conn.now()
            counters.latencies.append((now, (now - received) * 1000))

    # --- fan-out ----------------------------------------------------------------------------

    async def _listen(self) -> None:
        delay = LISTEN_BACKOFF_START_SEC
        while True:
            client = Redis.from_url(
                self._redis_url,
                decode_responses=True,
                socket_connect_timeout=2.0,
                socket_keepalive=True,
            )
            pubsub = client.pubsub(ignore_subscribe_messages=True)
            try:
                await pubsub.psubscribe(gb.BROADCAST_PATTERN)
                self.subscribed.set()
                delay = LISTEN_BACKOFF_START_SEC
                while True:
                    message = await pubsub.get_message(
                        ignore_subscribe_messages=True, timeout=LISTEN_POLL_SEC
                    )
                    if message is not None and message.get("type") == "pmessage":
                        self.on_broadcast(message["channel"], message["data"])
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # Redis restart etc.; the tick resyncs meanwhile
                self.subscribed.clear()
                logger.warning(
                    "golden bell broadcast listener failed (%s) — retry in %.1fs",
                    type(exc).__name__,
                    delay,
                )
            finally:
                with contextlib.suppress(Exception):
                    await pubsub.aclose()
                with contextlib.suppress(Exception):
                    await client.aclose()
            await asyncio.sleep(delay)
            delay = min(delay * 2, LISTEN_BACKOFF_MAX_SEC)

    def on_broadcast(self, channel: str, data: str) -> None:
        event_id = gb.event_id_of_channel(channel)
        if event_id is None or event_id not in self.events:
            return
        if gb.Broadcast.decode(data) is None:
            logger.debug("ignored malformed golden bell broadcast on %s", channel)
            return
        self.schedule_sync(event_id)

    def schedule_sync(self, event_id: int) -> None:
        """Coalesce: one sync per event at a time, one more if signals came in meanwhile."""
        task = self._sync_tasks.get(event_id)
        if task is not None and not task.done():
            self._dirty.add(event_id)
            return
        self._sync_tasks[event_id] = asyncio.create_task(
            self._sync_loop(event_id), name=f"rt-gb-sync-{event_id}"
        )

    async def _sync_loop(self, event_id: int) -> None:
        try:
            while True:
                self._dirty.discard(event_id)
                try:
                    await self.sync_event(event_id)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # the next tick tries again
                    logger.warning("golden bell sync failed event=%s (%s)", event_id, exc)
                if event_id not in self._dirty:
                    return
        finally:
            if self._sync_tasks.get(event_id) is asyncio.current_task():
                del self._sync_tasks[event_id]

    async def sync_event(self, event_id: int) -> None:
        async with self._lock(event_id):
            conns = [c for c in self.events.get(event_id, ()) if not c.closing]
            if not conns:
                return
            state = await gb.read_state(self._redis, event_id)
            if state is None:
                return
            current = m.version(state)
            stale = [c for c in conns if session(c).seen != current]
            if stale:
                await self._deliver(event_id, state, stale)

    async def _deliver(self, event_id: int, state: gb.GbState, conns: list[Connection]) -> None:
        current = m.version(state)
        seq, step = current
        question_text: str | None = None
        reveal_text: str | None = None
        plans: list[tuple[Connection, str]] = []
        need: set[int] = set()
        for conn in conns:
            s = session(conn)
            if state.phase == gb.Phase.ENDED:
                plan = "ended"
            elif step == m.STEP_QUESTION and s.seen in ((seq - 1, 0), (seq - 1, m.STEP_REVEAL)):
                plan = "question"
            elif step == m.STEP_REVEAL and s.seen == (seq, m.STEP_QUESTION):
                plan = "reveal"
            else:
                plan = "full"
            plans.append((conn, plan))
            if plan != "question" and s.participant_id is not None:
                need.add(s.participant_id)
        view: View | None = None
        if any(plan != "question" for _conn, plan in plans):
            view = await self._view(event_id, state, sorted(need))
        for conn, plan in plans:
            s = session(conn)
            me = None if view is None or s.participant_id is None else view.me.get(s.participant_id)
            if plan == "question":
                question_text = question_text or m.question_message(state)
                if question_text is not None:
                    conn.send(question_text)
            elif plan == "reveal":
                assert view is not None
                reveal_text = reveal_text or m.reveal_message(state)
                if reveal_text is not None:
                    conn.send(reveal_text)
                if me is not None and me.eliminated_seq == seq:
                    conn.send(m.eliminated_message(seq))
                conn.send(m.board_message(view.top, view.participants, me))
            elif plan == "ended":
                assert view is not None
                conn.send(m.ended_message(view.participants, me))
                conn.send_then_close(m.EVENT_ENDED)
            else:
                assert view is not None
                self._send_full(conn, s, state, view)
            s.seen = current

    def _send_full(self, conn: Connection, s: GbSession, state: gb.GbState, view: View) -> None:
        """state → question (question/closed/reveal) → reveal → board (seq ≥ 1) → ended."""
        me = None if s.participant_id is None else view.me.get(s.participant_id)
        totals = self._totals.get(s.event_id)
        conn.send(
            m.state_message(
                state,
                event_id=s.event_id,
                now_ms=view.now_ms,
                online=totals[0].get("online", 0) if totals else 0,
                alive=view.alive,
                role=s.role,
                me=me,
            )
        )
        if state.phase in (gb.Phase.QUESTION, gb.Phase.REVEAL):
            question = m.question_message(state)
            if question is not None:
                conn.send(question)
        if state.phase == gb.Phase.REVEAL:
            reveal = m.reveal_message(state)
            if reveal is not None:
                conn.send(reveal)
        if state.seq >= 1:
            conn.send(m.board_message(view.top, view.participants, me))
        if state.phase == gb.Phase.ENDED:
            conn.send(m.ended_message(view.participants, me))
            conn.send_then_close(m.EVENT_ENDED)

    async def _view(self, event_id: int, state: gb.GbState, pids: list[int]) -> View:
        k = gb.GbKeys(event_id)
        chunks = _chunks(pids)
        per_chunk = 5 if state.seq >= 1 else 4
        async with self._redis.pipeline(transaction=False) as pipe:
            pipe.time()
            pipe.scard(k.alive)
            pipe.zcard(k.board)
            pipe.zrevrange(k.board, 0, m.TOP_N - 1, withscores=True)
            for chunk in chunks:
                pipe.hmget(k.nick, chunk)
                pipe.smismember(k.alive, chunk)
                pipe.zmscore(k.board, chunk)
                pipe.hmget(k.eliminated, chunk)
                if state.seq >= 1:
                    pipe.hmget(k.answered(state.seq), chunk)
            res = await pipe.execute()
        seconds, micros = res[0]
        now_ms = int(seconds) * 1000 + int(micros) // 1000
        top_raw: list[tuple[str, float]] = res[3]
        rows: dict[int, tuple[str | None, bool, float, int | None, bool]] = {}
        for index, chunk in enumerate(chunks):
            base = 4 + index * per_chunk
            nicks, alive, zs, elim = res[base], res[base + 1], res[base + 2], res[base + 3]
            answered = res[base + 4] if state.seq >= 1 else [None] * len(chunk)
            for i, pid in enumerate(chunk):
                rows[pid] = (
                    nicks[i],
                    bool(alive[i]),
                    float(zs[i] or 0),
                    _seq_or_none(elim[i]),
                    answered[i] is not None,
                )
        distinct = sorted({row[2] for row in rows.values()})
        async with self._redis.pipeline(transaction=False) as pipe:
            pipe.hmget(k.nick, [member for member, _z in top_raw] or ["-"])
            for z in distinct:
                pipe.zcount(k.board, f"({z!r}", "+inf")
            res2 = await pipe.execute()
        top = m.top_entries(top_raw, res2[0][: len(top_raw)])
        rank_of = {z: 1 + int(count) for z, count in zip(distinct, res2[1:], strict=True)}
        me = {
            pid: m.Me(
                participant_id=pid,
                nickname=nick,
                alive=alive,
                z=z,
                rank=rank_of[z],
                answered=answered,
                eliminated_seq=elim,
            )
            for pid, (nick, alive, z, elim, answered) in rows.items()
        }
        return View(now_ms=now_ms, alive=int(res[1]), participants=int(res[2]), top=top, me=me)

    # --- 1-second tick ----------------------------------------------------------------------

    async def tick(self) -> None:
        for event_id in list(self.events):
            conns = [c for c in self.events.get(event_id, ()) if not c.closing]
            if not conns:
                continue
            try:
                await self._tick_event(event_id, conns)
            except Exception as exc:  # one event never stops the others (or the presence)
                logger.warning("golden bell tick failed event=%s (%s)", event_id, exc)

    async def _tick_event(self, event_id: int, conns: list[Connection]) -> None:
        k = gb.GbKeys(event_id)
        loop = asyncio.get_running_loop()
        counters = self._counters.setdefault(event_id, _Counters())
        now = loop.time()
        elapsed = now - counters.last_tick if counters.last_tick is not None else 0.0
        per_sec = round(counters.accepted / elapsed) if elapsed > 0 else counters.accepted
        counters.accepted = 0
        counters.last_tick = now
        while counters.latencies and counters.latencies[0][0] < now - LATENCY_WINDOW_SEC:
            counters.latencies.popleft()
        online = sum(1 for c in conns if not session(c).is_host)
        members = await self.scripts.stats(
            keys=[k.instances, k.stats(self.instance_id)],
            args=[
                self.instance_id,
                gb.STATS_TTL_MS,
                gb.INSTANCE_WINDOW_MS,
                online,
                per_sec,
                p95(ms for _at, ms in counters.latencies),
            ],
        )
        async with self._redis.pipeline(transaction=False) as pipe:
            pipe.hgetall(k.state)
            for member in members:
                pipe.hgetall(k.stats(member))
            res = await pipe.execute()
        totals = gb.sum_instance_stats(res[1:])
        servers = len(members)  # refreshed within the last 10 s (this one included)
        self._totals[event_id] = (totals, servers)
        state = gb.GbState.from_hash(res[0])
        if state is None:
            return
        current = m.version(state)
        if any(session(c).seen != current for c in conns):
            self.schedule_sync(event_id)  # a lost or late broadcast
        hosts = [c for c in conns if session(c).is_host and session(c).seen == current]
        if hosts:
            await self._send_host_stats(event_id, state, hosts, totals, servers)

    async def _send_host_stats(
        self,
        event_id: int,
        state: gb.GbState,
        hosts: list[Connection],
        totals: dict[str, int],
        servers: int,
    ) -> None:
        k = gb.GbKeys(event_id)
        async with self._redis.pipeline(transaction=False) as pipe:
            pipe.scard(k.alive)
            pipe.zcard(k.board)
            pipe.zrevrange(k.board, 0, m.TOP_N - 1, withscores=True)
            if state.seq >= 1:
                pipe.hlen(k.answered(state.seq))
                pipe.hgetall(k.dist(state.seq))
            res = await pipe.execute()
        top_raw: list[tuple[str, float]] = res[2]
        nicks = await self._redis.hmget(k.nick, [m_ for m_, _z in top_raw]) if top_raw else []
        stats_text = m.host_stats_message(
            state,
            answered=int(res[3]) if state.seq >= 1 else 0,
            alive=int(res[0]),
            distribution=gb.distribution_of(res[4], state.choice_count) if state.seq >= 1 else [],
            totals=totals,
            servers=servers,
        )
        board_text = m.board_message(m.top_entries(top_raw, nicks), int(res[1]), None)
        for host in hosts:
            host.send(stats_text)
            host.send(board_text)

"""`gb:{id}:answers` consumer (group `gb-grader`) for every event in `gb:active`.

04-api.md §4 + D45 H2·H4·N1·N4. One pass (`Grader.step`):

1. ``SMEMBERS gb:active`` → the answer streams to read (Core creates each group at start;
   a missing group is created from id 0, a missing stream is skipped — never created here).
2. Every ``RECLAIM_EVERY_SEC``: ``XAUTOCLAIM`` entries idle for ``RECLAIM_IDLE_MS`` (a dead
   worker's, or ours after a failed DB write) — they are retried.
3. ``XREADGROUP >`` over all streams. ``kind=answer`` is graded in Redis first
   (``GRADE_LUA``: only the first ``SADD graded:{seq}`` counts → ``correct:{seq}`` +
   ``board``), then buffered. A missing ``answer_key`` entry is reloaded from the DB
   (``gb_questions JOIN questions``).
4. The buffer goes to ``gb_answers`` (``INSERT … ON CONFLICT DO NOTHING``) every
   ``FLUSH_ROWS`` rows or ``FLUSH_INTERVAL_SEC``, and only then is XACKed. A DB failure
   leaves the entries pending: their grading already counts in Redis, so ``reveal`` never
   waits on the DB. After ``MAX_RETRIES`` retries they go to the DLQ.
5. Entries that cannot be graded (malformed, unknown kind or seq) → ``failed:{seq}`` (when
   participant and seq are readable) → ``dlq:gb:{id}:answers`` (TTL 7 d) + XACK.
6. ``kind=end``: flush, then finalize only when the group has no other pending entry and
   lag 0. Otherwise the end stays pending (no ACK) and is rechecked every
   ``END_RECHECK_SEC`` by this loop; each recheck re-claims it (``XCLAIM … JUSTID``) so it
   never looks idle to another worker's XAUTOCLAIM. Finalize (one DB transaction,
   ``finalize.py``) → 1-day TTL on the event keys, 7 days on the DLQ → ``SREM gb:active``
   → XACK end. Every step is idempotent, so a crash anywhere only repeats work.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError, ResponseError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.golden_bell.finalize import finalize_event
from campus_common import golden_bell as gb
from campus_common.db import get_session_factory
from campus_common.models import GbAnswer, GbParticipant, GbQuestion, Question
from campus_common.time import utc_now

logger = logging.getLogger("app.golden_bell.grader")

READ_COUNT = 500  # per stream and XREADGROUP call
READ_BLOCK_MS = 200  # short: the flush (1 s) and the end recheck (1 s) run in this loop
FLUSH_ROWS = 500
FLUSH_INTERVAL_SEC = 1.0
RECLAIM_IDLE_MS = 15_000
RECLAIM_EVERY_SEC = 5.0
END_RECHECK_SEC = 1.0
MAX_RETRIES = 3
IDLE_WAIT_SEC = 1.0  # no active event: look at gb:active again after this
BACKOFF_MAX_SEC = 30.0
DLQ_MAXLEN = 100_000

_DB_ERRORS = (SQLAlchemyError, OSError)


@dataclass
class GraderStats:
    graded: int = 0  # answers newly graded in Redis
    stored: int = 0  # gb_answers rows written (new or already there)
    dead: int = 0  # entries sent to the DLQ
    flush_failures: int = 0
    finalized: int = 0


@dataclass
class _Buffered:
    event_id: int
    message_id: str
    fields: dict[str, str]
    deliveries: int
    participant_id: int
    seq: int
    row: dict[str, Any]


@dataclass
class _HeldEnd:
    message_id: str
    next_check: float = 0.0


@dataclass
class _Entry:
    event_id: int
    message_id: str
    fields: dict[str, str] | None
    deliveries: int = 1


def _event_of_stream(stream: str) -> int | None:
    parts = stream.split(":")
    if len(parts) != 3 or parts[0] != "gb" or parts[2] != "answers":
        return None
    raw = parts[1]
    return int(raw) if raw.isascii() and raw.isdigit() and len(raw) <= 18 else None


def _stream_entries(response: Any) -> list[tuple[str, str, dict[str, str] | None]]:
    """XREADGROUP reply (RESP2 list or RESP3 dict) → (stream, id, fields)."""
    if not response:
        return []
    out: list[tuple[str, str, dict[str, str] | None]] = []
    if isinstance(response, dict):
        for stream, wrapped in response.items():
            for entries in wrapped:
                out.extend((stream, e[0], e[1]) for e in entries)
    else:
        for stream, entries in response:
            out.extend((stream, e[0], e[1]) for e in entries)
    return out


def _best_effort_ids(fields: Mapping[str, str]) -> tuple[int | None, int | None]:
    try:
        msg = gb.parse_answer_message(fields)
    except gb.InvalidAnswerMessage as exc:
        return exc.participant_id, exc.seq
    return msg.participant_id, msg.seq


class Grader:
    def __init__(
        self,
        redis: Redis,
        consumer: str,
        *,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        active_key: str = gb.GB_ACTIVE_KEY,
        group: str = gb.GRADER_GROUP,
        block_ms: int = READ_BLOCK_MS,
        flush_rows: int = FLUSH_ROWS,
        flush_interval_sec: float = FLUSH_INTERVAL_SEC,
        reclaim_idle_ms: int = RECLAIM_IDLE_MS,
        reclaim_every_sec: float = RECLAIM_EVERY_SEC,
        end_recheck_sec: float = END_RECHECK_SEC,
        max_retries: int = MAX_RETRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.redis = redis
        self.consumer = consumer
        self._session_factory = session_factory
        self.active_key = active_key
        self.group = group
        self.block_ms = block_ms
        self.flush_rows = flush_rows
        self.flush_interval_sec = flush_interval_sec
        self.reclaim_idle_ms = reclaim_idle_ms
        self.reclaim_every_sec = reclaim_every_sec
        self.end_recheck_sec = end_recheck_sec
        self.max_retries = max_retries
        self.clock = clock
        self.scripts = gb.GbScripts.register(redis)
        self.stats = GraderStats()
        self.buffer: list[_Buffered] = []
        self.buffer_since: float | None = None
        self.held: dict[int, _HeldEnd] = {}
        self.streams = 0  # answer streams read by the last pass
        self._groups: set[int] = set()
        self._missing_warned: set[int] = set()
        self._last_reclaim: dict[int, float] = {}
        self._key_loaded: set[int] = set()

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        return self._session_factory or get_session_factory()

    # --- one pass ---------------------------------------------------------------------------

    async def step(self) -> bool:
        """One read-and-process pass. Returns False when there was nothing to read."""
        streams = await self._streams()
        self.streams = len(streams)
        if not streams:
            await self.flush()
            await self._check_held()
            return False
        entries: list[_Entry] = []
        now = self.clock()
        for event_id, stream in streams.items():
            if now - self._last_reclaim.get(event_id, float("-inf")) >= self.reclaim_every_sec:
                self._last_reclaim[event_id] = now
                entries.extend(await self._reclaim(event_id, stream))
        try:
            response = await self.redis.xreadgroup(
                self.group,
                self.consumer,
                {stream: ">" for stream in streams.values()},
                count=READ_COUNT,
                block=self._block_ms() if not entries else None,
            )
        except ResponseError as exc:
            if "NOGROUP" not in str(exc):
                raise
            self._groups.clear()  # a stream disappeared (expired / deleted): look again
            response = None
        for stream, message_id, fields in _stream_entries(response):
            event_id = _event_of_stream(stream)
            if event_id is not None:
                entries.append(_Entry(event_id, message_id, fields))
        for entry in entries:
            await self._handle(entry)
        if self.buffer and (
            len(self.buffer) >= self.flush_rows
            or self.clock() - (self.buffer_since or 0.0) >= self.flush_interval_sec
        ):
            await self.flush()
        await self._check_held()
        return bool(entries)

    def _block_ms(self) -> int | None:
        """Block until the next flush / end recheck is due (never 0 = forever)."""
        wait = self.block_ms / 1000
        now = self.clock()
        if self.buffer_since is not None:
            wait = min(wait, self.buffer_since + self.flush_interval_sec - now)
        for held in self.held.values():
            wait = min(wait, held.next_check - now)
        ms = int(wait * 1000)
        return ms if ms >= 1 else None

    async def _streams(self) -> dict[int, str]:
        raw = await self.redis.smembers(self.active_key)
        out: dict[int, str] = {}
        for member in sorted(raw):
            if not member.isascii() or not member.isdigit() or len(member) > 18:
                continue
            event_id = int(member)
            stream = gb.GbKeys(event_id).answers
            if event_id in self._groups or await self._ensure_group(event_id, stream):
                out[event_id] = stream
        return out

    async def _ensure_group(self, event_id: int, stream: str) -> bool:
        if not await self.redis.exists(stream):
            if event_id not in self._missing_warned:
                self._missing_warned.add(event_id)
                logger.warning("gb event=%s is in %s but has no stream", event_id, self.active_key)
            return False
        try:
            await self.redis.xgroup_create(stream, self.group, id="0")
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise
        self._groups.add(event_id)
        self._missing_warned.discard(event_id)
        return True

    async def _reclaim(self, event_id: int, stream: str) -> list[_Entry]:
        claimed = await self.redis.xautoclaim(
            stream,
            self.group,
            self.consumer,
            min_idle_time=self.reclaim_idle_ms,
            start_id="0-0",
            count=READ_COUNT,
        )
        found = [(e[0], e[1]) for e in (claimed[1] if claimed else [])]
        if not found:
            return []
        pending = await self.redis.xpending_range(
            stream,
            self.group,
            min=found[0][0],
            max=found[-1][0],
            count=len(found) * 2 + 10,
            consumername=self.consumer,
        )
        times = {p["message_id"]: int(p["times_delivered"]) for p in pending}
        return [_Entry(event_id, mid, fields, times.get(mid, 2)) for mid, fields in found]

    # --- one entry --------------------------------------------------------------------------

    async def _handle(self, entry: _Entry) -> None:
        k = gb.GbKeys(entry.event_id)
        fields = entry.fields
        if fields is None:  # deleted while pending
            await self.redis.xack(k.answers, self.group, entry.message_id)
            return
        kind = fields.get("kind")
        if kind == gb.KIND_END:  # never to the DLQ: it closes the event
            held = self.held.get(entry.event_id)
            if held is None or held.message_id != entry.message_id:
                self.held[entry.event_id] = _HeldEnd(entry.message_id)
            return
        pid, seq = _best_effort_ids(fields)
        if entry.deliveries > self.max_retries + 1:
            # earlier deliveries never finished (worker killed mid-processing)
            reason = f"max_retries({self.max_retries}): {entry.deliveries - 1} deliveries"
            await self._dead(entry.event_id, entry.message_id, fields, reason, pid, seq)
            return
        if kind != gb.KIND_ANSWER:
            await self._dead(entry.event_id, entry.message_id, fields, "invalid_kind", pid, seq)
            return
        try:
            msg = gb.parse_answer_message(fields)
        except gb.InvalidAnswerMessage as exc:
            reason = f"invalid_message: {exc}"
            await self._dead(entry.event_id, entry.message_id, fields, reason, pid, seq)
            return
        try:
            correct = await self._grade(entry.event_id, msg)
        except _DB_ERRORS as exc:  # answer key reload failed: retry later (stays pending)
            await self._retry_or_dead(entry, msg.participant_id, msg.seq, exc)
            return
        if correct is None:
            await self._dead(
                entry.event_id, entry.message_id, fields, "unknown_seq", msg.participant_id, msg.seq
            )
            return
        if not self.buffer:
            self.buffer_since = self.clock()
        self.buffer.append(
            _Buffered(
                event_id=entry.event_id,
                message_id=entry.message_id,
                fields=fields,
                deliveries=entry.deliveries,
                participant_id=msg.participant_id,
                seq=msg.seq,
                row={
                    "participant_id": msg.participant_id,
                    "seq": msg.seq,
                    "answer_id": uuid.UUID(msg.answer_id),
                    "answer": msg.answer,
                    "is_correct": correct,
                    "latency_ms": msg.latency_ms,
                    "received_at": datetime.fromtimestamp(msg.received_at / 1000, UTC),
                },
            )
        )

    async def _grade(self, event_id: int, msg: gb.AnswerMessage) -> bool | None:
        """Redis grading. None: no answer key for that seq (not in Redis, not in the DB)."""
        k = gb.GbKeys(event_id)
        keys = [k.graded(msg.seq), k.correct(msg.seq), k.board, k.answer_key]
        args = [msg.participant_id, msg.seq, msg.answer, msg.latency_ms]
        result = await self.scripts.grade(keys=keys, args=args)
        if int(result[0]) == -1 and event_id not in self._key_loaded:
            await self._load_answer_key(event_id)
            result = await self.scripts.grade(keys=keys, args=args)
        if int(result[0]) == -1:
            return None
        if int(result[0]) == 1:
            self.stats.graded += 1
        return bool(int(result[1]))

    async def _load_answer_key(self, event_id: int) -> None:
        async with self.session_factory() as session:
            rows = (
                await session.execute(
                    select(GbQuestion.seq, Question.kind, Question.choices, Question.answer)
                    .join(Question, Question.id == GbQuestion.question_id)
                    .where(GbQuestion.event_id == event_id)
                )
            ).all()
        mapping: dict[str, int] = {}
        for seq, kind, choices, answer in rows:
            try:
                mapping[str(seq)] = gb.answer_index(kind, choices, answer)
            except ValueError:
                logger.warning("gb event=%s seq=%s: answer is not gradable", event_id, seq)
        if mapping:
            await self.redis.hset(gb.GbKeys(event_id).answer_key, mapping=mapping)
        self._key_loaded.add(event_id)
        logger.info("gb event=%s answer_key reloaded from DB (%d)", event_id, len(mapping))

    async def _retry_or_dead(
        self, entry: _Entry, pid: int | None, seq: int | None, exc: BaseException
    ) -> None:
        if entry.deliveries >= self.max_retries + 1:
            reason = f"max_retries({self.max_retries}): {type(exc).__name__}"
            await self._dead(entry.event_id, entry.message_id, entry.fields or {}, reason, pid, seq)
            return
        logger.warning(
            "gb event=%s message=%s failed (%s), delivery %d — will retry",
            entry.event_id,
            entry.message_id,
            type(exc).__name__,
            entry.deliveries,
        )

    async def _dead(
        self,
        event_id: int,
        message_id: str,
        fields: Mapping[str, str],
        reason: str,
        pid: int | None,
        seq: int | None,
    ) -> None:
        """failed:{seq} first (so reveal never waits on it), then DLQ + XACK together."""
        k = gb.GbKeys(event_id)
        if pid is not None and seq is not None:
            await self.scripts.fail(keys=[k.graded(seq), k.failed(seq)], args=[pid])
        entry = {
            **{f: v for f, v in fields.items() if f not in {"source_id", "reason", "failed_at"}},
            "source_id": message_id,
            "reason": reason,
            "failed_at": utc_now().isoformat(),
        }
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.xadd(k.dlq, entry, maxlen=DLQ_MAXLEN, approximate=True)
            pipe.expire(k.dlq, gb.DLQ_TTL_SEC)
            pipe.xack(k.answers, self.group, message_id)
            await pipe.execute()
        self.stats.dead += 1
        logger.warning("gb event=%s message=%s → %s (%s)", event_id, message_id, k.dlq, reason)

    # --- storage ----------------------------------------------------------------------------

    async def flush(self) -> bool:
        """Write the buffer to gb_answers, then XACK. False when the DB write failed."""
        if not self.buffer:
            return True
        batch, self.buffer, self.buffer_since = self.buffer, [], None
        try:
            async with self.session_factory() as session:
                pids = sorted({b.participant_id for b in batch})
                known = set(
                    (
                        await session.execute(
                            select(GbParticipant.id, GbParticipant.event_id).where(
                                GbParticipant.id.in_(pids)
                            )
                        )
                    ).all()
                )
                rows = [b.row for b in batch if (b.participant_id, b.event_id) in known]
                if rows:
                    await session.execute(insert(GbAnswer).values(rows).on_conflict_do_nothing())
                await session.commit()
        except _DB_ERRORS as exc:
            self.stats.flush_failures += 1
            logger.warning(
                "gb_answers flush failed (%s): %d entries", type(exc).__name__, len(batch)
            )
            for b in batch:  # graded already, so failed:{seq} stays untouched for these
                await self._retry_or_dead(
                    _Entry(b.event_id, b.message_id, b.fields, b.deliveries),
                    b.participant_id,
                    b.seq,
                    exc,
                )
            return False
        self.stats.stored += len(rows)
        by_stream: dict[str, list[str]] = {}
        for b in batch:
            if (b.participant_id, b.event_id) not in known:
                await self._dead(
                    b.event_id, b.message_id, b.fields, "unknown_participant", None, None
                )
                continue
            by_stream.setdefault(gb.GbKeys(b.event_id).answers, []).append(b.message_id)
        async with self.redis.pipeline(transaction=False) as pipe:
            for stream, ids in by_stream.items():
                pipe.xack(stream, self.group, *ids)
            await pipe.execute()
        return True

    # --- end of an event --------------------------------------------------------------------

    async def _check_held(self) -> None:
        now = self.clock()
        for event_id, held in list(self.held.items()):
            if held.next_check > now:
                continue
            held.next_check = now + self.end_recheck_sec
            await self._try_finalize(event_id, held)

    async def _try_finalize(self, event_id: int, held: _HeldEnd) -> None:
        k = gb.GbKeys(event_id)
        # keep it ours and fresh, so no XAUTOCLAIM elsewhere takes it over while we wait
        claimed = await self.redis.xclaim(
            k.answers,
            self.group,
            self.consumer,
            min_idle_time=0,
            message_ids=[held.message_id],
            justid=True,
        )
        if not claimed:  # no longer pending: another worker finished the event
            self.held.pop(event_id, None)
            return
        if not await self.flush():
            return
        if not await self._drained(k, held.message_id):
            return
        try:
            async with self.session_factory() as session:
                result = await finalize_event(session, self.redis, event_id)
        except _DB_ERRORS as exc:
            logger.warning("gb event=%s finalize failed (%s) — retry", event_id, type(exc).__name__)
            return
        if not result.found:
            logger.warning("gb event=%s finalize: no gb_events row", event_id)
        async with self.redis.pipeline(transaction=False) as pipe:
            for key in k.expiring_keys(result.question_count):
                pipe.expire(key, gb.EVENT_TTL_SEC)
            pipe.expire(k.dlq, gb.DLQ_TTL_SEC)
            await pipe.execute()
        await self.redis.srem(self.active_key, str(event_id))
        await self.redis.xack(k.answers, self.group, held.message_id)
        self.held.pop(event_id, None)
        self._groups.discard(event_id)
        self._key_loaded.discard(event_id)
        self._last_reclaim.pop(event_id, None)
        self.stats.finalized += 1
        logger.info(
            "gb event=%s finalized participants=%d recomputed=%s",
            event_id,
            result.participants,
            result.recomputed,
        )

    async def _drained(self, k: gb.GbKeys, end_id: str) -> bool:
        """Only the end itself is pending in the group, and nothing is left undelivered."""
        summary = await self.redis.xpending(k.answers, self.group)
        if int(summary.get("pending") or 0) != 1 or summary.get("min") != end_id:
            return False
        group = next(
            (g for g in await self.redis.xinfo_groups(k.answers) if g["name"] == self.group),
            None,
        )
        if group is None:
            return False
        lag = group.get("lag")
        if lag is not None:
            return int(lag) == 0
        info = await self.redis.xinfo_stream(k.answers)
        return group.get("last-delivered-id") == info.get("last-generated-id")


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
    except TimeoutError:
        pass


async def run_grader(
    redis: Redis,
    consumer: str,
    *,
    stop: asyncio.Event,
    idle_wait_sec: float = IDLE_WAIT_SEC,
    **options: Any,
) -> GraderStats:
    """Run until `stop` is set; never raises (errors → log + backoff), flushes on the way out."""
    grader = Grader(redis, consumer, **options)
    failures = 0
    logger.info("gb grader started consumer=%s group=%s", consumer, grader.group)
    while not stop.is_set():
        try:
            had_work = await grader.step()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # Redis down, unexpected data: keep the worker alive
            failures += 1
            delay = min(2.0 ** (failures - 1), BACKOFF_MAX_SEC)
            if isinstance(exc, RedisError | OSError):
                logger.warning(
                    "gb grader redis error (%s) — retry in %.0fs", type(exc).__name__, delay
                )
            else:
                logger.exception("gb grader pass failed — retry in %.0fs", delay)
            await _wait(stop, delay)
            continue
        failures = 0
        if not had_work and not grader.streams:  # nothing to read: XREADGROUP did not block
            await _wait(stop, idle_wait_sec)
    try:
        await grader.flush()
    except Exception as exc:  # pending entries are retried by the next worker
        logger.warning("gb grader final flush failed (%s)", type(exc).__name__)
    logger.info(
        "gb grader stopped graded=%d stored=%d dead=%d finalized=%d",
        grader.stats.graded,
        grader.stats.stored,
        grader.stats.dead,
        grader.stats.finalized,
    )
    return grader.stats

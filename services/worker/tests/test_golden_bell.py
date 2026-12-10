"""Golden bell grader (F-GB): Redis grading, gb_answers batches, DLQ, end → finalize.

- DB: a throwaway clone per test (`db_url`, tests/conftest.py).
- Redis: a DB reserved for tests (``WORKER_TEST_REDIS_DB``, else 10 + WORKTREE_SLOT % 6 — the
  same one Core/Realtime tests use), flushed before and after each test. Never the dev DB:
  the grader reads the shared ``gb:active`` set.
- Core (start/join/next/reveal/end) and Realtime (answer intake) are simulated with the
  shared Lua scripts, so the Worker runs against the real Redis protocol.
"""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import pytest
from redis.asyncio import Redis
from sqlalchemy import select, text, update

from app.golden_bell.finalize import finalize_event
from app.golden_bell.grader import Grader, run_grader
from campus_common import golden_bell as gb
from campus_common.config import get_settings
from campus_common.db import get_session_factory
from campus_common.models import (
    Building,
    Experiment,
    ExperimentType,
    GbAnswer,
    GbEvent,
    GbParticipant,
    GbQuestion,
    Question,
)

U = gb.SCORE_UNIT
QUESTIONS: list[tuple[str, list[str] | None, Any]] = [
    ("choice", ["A", "B", "C"], "B"),  # answer index 1
    ("ox", None, False),  # X -> 1
    ("predict", ["RR", "SJF"], "RR"),  # 0
]


def _test_redis_url() -> str:
    base = get_settings().redis_url.get_secret_value()
    override = os.environ.get("WORKER_TEST_REDIS_DB")
    db = int(override) if override else 10 + get_settings().worktree_slot % 6
    parts = urlsplit(base)
    current = parts.path.strip("/")
    if (int(current) if current.isdigit() else 0) == db:
        raise RuntimeError("test Redis DB would be the dev DB; set WORKER_TEST_REDIS_DB")
    return urlunsplit((parts.scheme, parts.netloc, f"/{db}", "", ""))


@pytest.fixture
async def redis(db_url: str) -> AsyncIterator[Redis]:
    client = Redis.from_url(_test_redis_url(), decode_responses=True)
    await client.flushdb()
    try:
        yield client
    finally:
        await client.flushdb()
        await client.aclose()


@dataclass
class Live:
    event_id: int
    pids: list[int]  # joined in `waiting` = survivors at the start
    question_ids: list[int]

    @property
    def k(self) -> gb.GbKeys:
        return gb.GbKeys(self.event_id)


async def make_event(redis: Redis, players: int, *, start: bool = True) -> Live:
    """DB rows (event live, questions, participants) + Core start + joins in `waiting`."""
    async with get_session_factory()() as s:
        building = Building(
            slug="os",
            kind="lab",
            name="운영체제",
            status="open",
            map_slot="lab-1",
            color="#4F7DF3",
            sort_order=1,
        )
        s.add_all([building, ExperimentType(key="cpu_scheduler", name="CPU", config_schema={})])
        await s.flush()
        exp = Experiment(
            slug="cpu",
            building_id=building.id,
            type_key="cpu_scheduler",
            title="cpu",
            config={},
            difficulty=1,
            content_path="content/cpu.md",
            content_hash="0" * 64,
            status="published",
        )
        s.add(exp)
        await s.flush()
        questions = [
            Question(
                experiment_id=exp.id,
                key=f"q{i}",
                kind=kind,
                body=f"q{i}",
                choices=choices,
                answer=answer,
                hints=["a", "b", "c"],
                explanation="e",
                source="content",
                verified=True,
                golden_bell_ok=True,
            )
            for i, (kind, choices, answer) in enumerate(QUESTIONS, start=1)
        ]
        s.add_all(questions)
        event = GbEvent(
            title="회차",
            scheduled_at=datetime.now(UTC),
            status="live",
            settings={"time_limit_sec": 10},
        )
        s.add(event)
        await s.flush()
        s.add_all(
            GbQuestion(event_id=event.id, seq=i, question_id=q.id)
            for i, q in enumerate(questions, start=1)
        )
        participants = [
            GbParticipant(event_id=event.id, guest_id=uuid.uuid4(), guest_nickname=f"p{i}")
            for i in range(players)
        ]
        s.add_all(participants)
        await s.commit()
        live = Live(event.id, [p.id for p in participants], [q.id for q in questions])
    if start:
        k = live.k
        pairs: list[Any] = []
        for seq, (kind, choices, answer) in enumerate(QUESTIONS, start=1):
            pairs += [seq, gb.answer_index(kind, choices, answer)]
        scripts = gb.GbScripts.register(redis)
        await scripts.start(
            keys=[
                k.state,
                k.answer_key,
                k.alive,
                k.board,
                k.nick,
                k.eliminated,
                k.answers,
                k.instances,
                gb.GB_ACTIVE_KEY,
            ],
            args=[live.event_id, len(QUESTIONS), 10_000, 500, 0, gb.GRADER_GROUP, *pairs],
        )
        for pid in live.pids:
            await join(redis, live, pid)
    return live


async def join(redis: Redis, live: Live, pid: int) -> list[Any]:
    k = live.k
    return await gb.GbScripts.register(redis).join(
        keys=[k.state, k.alive, k.board, k.nick, gb.ticket_key(uuid.uuid4().hex)],
        args=[pid, f"p{pid}", "{}", 30],
    )


async def add_participant(live: Live) -> int:
    async with get_session_factory()() as s:
        p = GbParticipant(event_id=live.event_id, guest_id=uuid.uuid4(), guest_nickname="late")
        s.add(p)
        await s.commit()
        return p.id


async def next_question(redis: Redis, live: Live, expected_seq: int) -> None:
    kind, choices, _answer = QUESTIONS[expected_seq]
    options = gb.question_choices(kind, choices)
    question = gb.public_question(expected_seq + 1, kind, "q", options)
    result = await gb.GbScripts.register(redis).next(
        keys=[live.k.state], args=[expected_seq, gb.dump_json(question), len(options)]
    )
    assert result[0] == "ok", result


async def answer(redis: Redis, live: Live, pid: int, seq: int, idx: int) -> list[Any]:
    k = live.k
    return await gb.GbScripts.register(redis).answer(
        keys=[k.state, k.alive, k.answered(seq), k.answers, k.dist(seq)],
        args=[pid, seq, idx, str(uuid.uuid4()), "rt-test"],
    )


async def close_and_reveal(redis: Redis, live: Live, seq: int) -> list[Any]:
    k = live.k
    now = await gb.redis_time_ms(redis)
    await redis.hset(k.state, mapping={"deadline_ts": now - 5_000})
    kind, choices, ans = QUESTIONS[seq - 1]
    return await gb.GbScripts.register(redis).reveal(
        keys=[
            k.state,
            k.alive,
            k.eliminated,
            k.answered(seq),
            k.graded(seq),
            k.failed(seq),
            k.correct(seq),
            k.dist(seq),
        ],
        args=[seq, gb.answer_index(kind, choices, ans), "e"],
    )


async def end(redis: Redis, live: Live) -> None:
    result = await gb.GbScripts.register(redis).end(keys=[live.k.state, live.k.answers])
    assert result[0] == "ok", result


def grader(redis: Redis, name: str = "w1", **kw: Any) -> Grader:
    options: dict[str, Any] = {
        "block_ms": 20,
        "flush_interval_sec": 0.0,
        "end_recheck_sec": 0.0,
        "reclaim_every_sec": 3600.0,
    }
    options.update(kw)
    return Grader(redis, name, **options)


async def drive(g: Grader, until: Any, steps: int = 200) -> None:
    for _ in range(steps):
        await g.step()
        if await until():
            return
    raise AssertionError("condition not reached")


async def finalized_at(event_id: int) -> datetime | None:
    async with get_session_factory()() as s:
        return await s.scalar(select(GbEvent.finalized_at).where(GbEvent.id == event_id))


async def answers_in_db(event_id: int) -> list[GbAnswer]:
    async with get_session_factory()() as s:
        return list(
            (
                await s.scalars(
                    select(GbAnswer)
                    .join(GbParticipant, GbParticipant.id == GbAnswer.participant_id)
                    .where(GbParticipant.event_id == event_id)
                    .order_by(GbAnswer.seq, GbAnswer.participant_id)
                )
            ).all()
        )


async def participants(event_id: int) -> dict[int, GbParticipant]:
    async with get_session_factory()() as s:
        rows = await s.scalars(select(GbParticipant).where(GbParticipant.event_id == event_id))
        return {p.id: p for p in rows}


async def pending(redis: Redis, live: Live) -> int:
    return int((await redis.xpending(live.k.answers, gb.GRADER_GROUP))["pending"])


# --- full flow ------------------------------------------------------------------------------


async def test_grade_store_reveal_and_finalize(redis: Redis) -> None:
    live = await make_event(redis, 4)
    p0, p1, p2, _p3 = live.pids
    k = live.k
    g = grader(redis)

    await next_question(redis, live, 0)
    for pid, idx in ((p0, 1), (p1, 1), (p2, 0)):  # p3 does not answer
        assert (await answer(redis, live, pid, 1, idx))[0] == "ack"
    await drive(g, lambda: _scard(redis, k.graded(1), 3))
    assert await redis.smembers(k.correct(1)) == {str(p0), str(p1)}
    assert g.stats.graded == 3
    reveal = await close_and_reveal(redis, live, 1)
    assert reveal[0] == "ok", reveal
    assert await redis.hgetall(k.eliminated) == {str(live.pids[2]): "1", str(live.pids[3]): "1"}

    spectator = await add_participant(live)  # first join after question 1 = spectator
    assert (await join(redis, live, spectator))[1] == 0

    await next_question(redis, live, 1)
    assert (await answer(redis, live, p0, 2, 1))[0] == "ack"  # ox false = X = 1: correct
    assert (await answer(redis, live, p1, 2, 0))[0] == "ack"  # wrong
    assert (await answer(redis, live, spectator, 2, 1)) == ["rejected", "eliminated"]
    await drive(g, lambda: _scard(redis, k.graded(2), 2))
    assert (await close_and_reveal(redis, live, 2))[0] == "ok"
    await end(redis, live)
    await drive(g, lambda: _finalized(live.event_id))

    rows = await answers_in_db(live.event_id)
    assert [(r.seq, r.participant_id, r.answer, r.is_correct) for r in rows] == [
        (1, p0, 1, True),
        (1, p1, 1, True),
        (1, p2, 0, False),
        (2, p0, 1, True),
        (2, p1, 0, False),
    ]
    latency = {
        pid: sum(r.latency_ms for r in rows if r.participant_id == pid and r.is_correct)
        for pid in (p0, p1)
    }
    final = await participants(live.event_id)
    assert (final[p0].final_score, final[p0].total_latency_ms) == (2, latency[p0])
    assert (final[p1].final_score, final[p1].total_latency_ms) == (1, latency[p1])
    assert [final[p].final_rank for p in (p0, p1)] == [1, 2]
    assert [final[p].eliminated_at_seq for p in live.pids] == [None, 2, 1, 1]
    # p2, p3 (0 points) and the spectator (0 points, never eliminated) share rank 3
    assert {final[p].final_rank for p in (p2, live.pids[3], spectator)} == {3}
    assert final[spectator].final_score == 0 and final[spectator].eliminated_at_seq is None

    async with get_session_factory()() as s:
        event = await s.get(GbEvent, live.event_id)
    assert event is not None and event.status == "ended" and event.finalized_at is not None
    assert not await redis.sismember(gb.GB_ACTIVE_KEY, str(live.event_id))
    assert await pending(redis, live) == 0
    for key in (k.state, k.board, k.answers, k.answer_key, k.graded(1), k.correct(2)):
        assert 0 < await redis.ttl(key) <= gb.EVENT_TTL_SEC, key
    assert g.stats.finalized == 1 and g.stats.dead == 0


async def _scard(redis: Redis, key: str, n: int) -> bool:
    return await redis.scard(key) >= n


async def _finalized(event_id: int) -> bool:
    return await finalized_at(event_id) is not None


async def test_end_with_zero_participants_finalizes(redis: Redis) -> None:
    live = await make_event(redis, 0)
    await end(redis, live)
    g = grader(redis)
    await drive(g, lambda: _finalized(live.event_id))
    assert not await redis.sismember(gb.GB_ACTIVE_KEY, str(live.event_id))
    assert await pending(redis, live) == 0


# --- idempotency ----------------------------------------------------------------------------


async def test_redelivery_after_a_crash_counts_once(redis: Redis) -> None:
    live = await make_event(redis, 2)
    p0, p1 = live.pids
    k = live.k
    await next_question(redis, live, 0)
    await answer(redis, live, p0, 1, 1)
    await answer(redis, live, p1, 1, 1)

    crashed = grader(redis, "crashed", flush_interval_sec=3600.0)
    await drive(crashed, lambda: _scard(redis, k.graded(1), 2))
    assert len(crashed.buffer) == 2  # graded in Redis, never stored nor ACKed
    board = dict(await redis.zrange(k.board, 0, -1, withscores=True))
    assert await pending(redis, live) == 2

    # the same content again under a new stream id (e.g. a replayed message)
    entries = await redis.xrange(k.answers)
    await redis.xadd(k.answers, entries[0][1])

    survivor = grader(redis, "survivor", reclaim_idle_ms=0, reclaim_every_sec=0.0)
    await drive(survivor, lambda: _no_pending(redis, live))
    assert dict(await redis.zrange(k.board, 0, -1, withscores=True)) == board
    assert await redis.smembers(k.correct(1)) == {str(p0), str(p1)}
    assert survivor.stats.graded == 0  # every SADD graded was already done
    rows = await answers_in_db(live.event_id)
    assert [(r.participant_id, r.seq) for r in rows] == [(p0, 1), (p1, 1)]
    assert await redis.xlen(k.dlq) == 0


async def _no_pending(redis: Redis, live: Live) -> bool:
    return await pending(redis, live) == 0


# --- two workers: end waits for the other's pending -----------------------------------------


async def test_end_waits_until_other_workers_pending_is_stored(redis: Redis) -> None:
    live = await make_event(redis, 3)
    k = live.k
    await next_question(redis, live, 0)
    for pid in live.pids:
        await answer(redis, live, pid, 1, 1)
    slow = grader(redis, "slow", flush_interval_sec=3600.0)
    await drive(slow, lambda: _scard(redis, k.graded(1), 3))
    await end(redis, live)

    ender = grader(redis, "ender")
    for _ in range(5):
        await ender.step()
    assert live.event_id in ender.held
    assert await finalized_at(live.event_id) is None
    assert await redis.sismember(gb.GB_ACTIVE_KEY, str(live.event_id))
    assert await pending(redis, live) == 4  # 3 answers (slow) + end (ender), none ACKed
    owners = {
        p["consumer"] for p in await redis.xpending_range(k.answers, gb.GRADER_GROUP, "-", "+", 10)
    }
    assert owners == {"slow", "ender"}

    assert await slow.flush()
    await drive(ender, lambda: _finalized(live.event_id))
    final = await participants(live.event_id)
    assert {p.final_score for p in final.values()} == {1}
    assert len(await answers_in_db(live.event_id)) == 3
    assert await pending(redis, live) == 0


async def test_held_end_stays_with_its_worker(redis: Redis) -> None:
    """The recheck re-claims the end (idle reset), so a 2nd worker's XAUTOCLAIM skips it."""
    live = await make_event(redis, 1)
    await next_question(redis, live, 0)
    await answer(redis, live, live.pids[0], 1, 1)
    slow = grader(redis, "slow", flush_interval_sec=3600.0)
    await drive(slow, lambda: _scard(redis, live.k.graded(1), 1))
    await end(redis, live)
    ender = grader(redis, "ender")
    await ender.step()
    await asyncio.sleep(0.3)
    await ender.step()  # recheck: XCLAIM JUSTID resets the idle time
    other = grader(redis, "other", reclaim_idle_ms=250, reclaim_every_sec=0.0)
    await other.step()
    held = await redis.xpending_range(live.k.answers, gb.GRADER_GROUP, "-", "+", 10)
    by_consumer = {p["consumer"]: p for p in held}
    assert "ender" in by_consumer and by_consumer["ender"]["times_delivered"] == 1
    assert other.held == {}


# --- failures -------------------------------------------------------------------------------


async def test_ungradable_answer_goes_to_dlq_and_unblocks_reveal(redis: Redis) -> None:
    live = await make_event(redis, 2)
    p0, p1 = live.pids
    k = live.k
    # seq 1 cannot be graded: not in answer_key, and the DB answer is not one of the choices
    await redis.hdel(k.answer_key, "1")
    async with get_session_factory()() as s:
        await s.execute(
            update(Question).where(Question.id == live.question_ids[0]).values(answer="Z")
        )
        await s.commit()
    await next_question(redis, live, 0)
    await answer(redis, live, p0, 1, 1)
    await answer(redis, live, p1, 1, 1)
    g = grader(redis)
    await drive(g, lambda: _no_pending(redis, live))
    assert await redis.smembers(k.failed(1)) == {str(p0), str(p1)}
    assert await redis.scard(k.graded(1)) == 0
    dlq = await redis.xrange(k.dlq)
    assert [f["reason"] for _id, f in dlq] == ["unknown_seq", "unknown_seq"]
    assert 0 < await redis.ttl(k.dlq) <= gb.DLQ_TTL_SEC
    assert await redis.hgetall(k.answer_key) == {"2": "1", "3": "0"}  # reloaded from DB
    reveal = await close_and_reveal(redis, live, 1)
    assert reveal[0] == "ok"  # pending = answered - graded - failed = 0
    state = await gb.read_state(redis, live.event_id)
    assert state is not None and state.lost == 2


async def test_malformed_entries_go_to_dlq(redis: Redis) -> None:
    live = await make_event(redis, 1)
    pid = live.pids[0]
    k = live.k
    good = {
        "kind": "answer",
        "participant_id": str(pid),
        "seq": "1",
        "answer": "1",
        "answer_id": str(uuid.uuid4()),
        "latency_ms": "10",
        "received_at": "1700000000000",
        "instance": "x",
    }
    await redis.xadd(k.answers, {**good, "answer_id": "nope"})
    await redis.xadd(k.answers, {**good, "seq": "2", "answer": "x"})
    await redis.xadd(k.answers, {**good, "participant_id": "abc"})
    await redis.xadd(k.answers, {"kind": "mystery"})
    g = grader(redis)
    await drive(g, lambda: _no_pending(redis, live))
    reasons = [f["reason"] for _id, f in await redis.xrange(k.dlq)]
    assert reasons[0].startswith("invalid_message") and reasons[1].startswith("invalid_message")
    assert reasons[2].startswith("invalid_message") and reasons[3] == "invalid_kind"
    assert await redis.smembers(k.failed(1)) == {str(pid)}
    assert await redis.smembers(k.failed(2)) == {str(pid)}
    assert g.stats.dead == 4 and await answers_in_db(live.event_id) == []


async def test_answer_key_reloaded_from_db(redis: Redis) -> None:
    live = await make_event(redis, 1)
    await redis.delete(live.k.answer_key)
    await next_question(redis, live, 0)
    await answer(redis, live, live.pids[0], 1, 1)
    g = grader(redis)
    await drive(g, lambda: _no_pending(redis, live))
    assert await redis.smembers(live.k.correct(1)) == {str(live.pids[0])}
    assert await redis.hgetall(live.k.answer_key) == {"1": "1", "2": "1", "3": "0"}


class _BrokenDb:
    """A session factory whose sessions cannot connect."""

    def __call__(self) -> "_BrokenDb":
        return self

    async def __aenter__(self) -> None:
        raise ConnectionRefusedError("db down")

    async def __aexit__(self, *exc: object) -> None:
        return None


async def test_db_failure_keeps_grading_and_dlqs_after_retries(redis: Redis) -> None:
    live = await make_event(redis, 2)
    k = live.k
    await next_question(redis, live, 0)
    for pid in live.pids:
        await answer(redis, live, pid, 1, 1)
    g = grader(redis, session_factory=_BrokenDb(), reclaim_idle_ms=0, reclaim_every_sec=0.0)  # type: ignore[arg-type]
    await g.step()
    assert g.stats.flush_failures == 1
    assert await redis.scard(k.graded(1)) == 2  # Redis grading is not blocked by the DB
    assert await pending(redis, live) == 2
    reveal = await close_and_reveal(redis, live, 1)
    assert reveal[0] == "ok"  # nothing waits on the DB
    await drive(g, lambda: _no_pending(redis, live), steps=20)
    dlq = await redis.xrange(k.dlq)
    assert len(dlq) == 2
    assert all(f["reason"] == "max_retries(3): ConnectionRefusedError" for _id, f in dlq)
    assert await redis.scard(k.failed(1)) == 0  # graded, so not a grading failure
    assert g.stats.flush_failures == 4  # 1 + MAX_RETRIES deliveries


async def test_missing_stream_is_not_created(redis: Redis) -> None:
    await redis.sadd(gb.GB_ACTIVE_KEY, "424242")
    g = grader(redis)
    assert await g.step() is False
    assert not await redis.exists(gb.GbKeys(424242).answers)


# --- final transaction ----------------------------------------------------------------------


async def test_finalize_ranks_ties_and_is_idempotent(redis: Redis) -> None:
    live = await make_event(redis, 5, start=False)
    a, b, c, d, e = live.pids
    k = live.k
    await redis.zadd(k.board, {str(a): 2 * U - 900, str(b): U - 500, str(c): U - 500, str(d): 0})
    await redis.zadd(k.board, {str(e): 1})  # 1 correct answer with 9_999_999 ms (decode edge)
    await redis.hset(k.eliminated, mapping={str(d): "1", str(b): "2", str(c): "2"})
    async with get_session_factory()() as s:
        first = await finalize_event(s, redis, live.event_id)
    assert first.recomputed and first.participants == 5 and first.question_count == 3
    rows = await participants(live.event_id)
    got = {
        pid: (p.final_score, p.total_latency_ms, p.final_rank, p.eliminated_at_seq)
        for pid, p in rows.items()
    }
    assert got == {
        a: (2, 900, 1, None),
        b: (1, 500, 2, 2),
        c: (1, 500, 2, 2),
        e: (1, U - 1, 4, None),
        d: (0, 0, 5, 1),
    }
    stamp = await finalized_at(live.event_id)
    await redis.delete(k.board)  # keys expiring later must not change the stored result
    async with get_session_factory()() as s:
        again = await finalize_event(s, redis, live.event_id)
    assert not again.recomputed
    assert await finalized_at(live.event_id) == stamp
    rows = await participants(live.event_id)
    assert {pid: (p.final_score, p.final_rank) for pid, p in rows.items()} == {
        pid: (v[0], v[2]) for pid, v in got.items()
    }
    async with get_session_factory()() as s:
        status = await s.scalar(
            text("SELECT status FROM gb_events WHERE id = :i"), {"i": live.event_id}
        )
    assert status == "ended"


# --- the loop -------------------------------------------------------------------------------


async def test_run_grader_loop_finalizes_and_stops(redis: Redis) -> None:
    live = await make_event(redis, 2)
    stop = asyncio.Event()
    task = asyncio.create_task(
        run_grader(
            redis,
            "loop",
            stop=stop,
            idle_wait_sec=0.05,
            block_ms=50,
            flush_interval_sec=0.05,
            end_recheck_sec=0.05,
        )
    )
    try:
        await next_question(redis, live, 0)
        await answer(redis, live, live.pids[0], 1, 1)
        await answer(redis, live, live.pids[1], 1, 0)
        for _ in range(100):
            if await redis.scard(live.k.graded(1)) == 2:
                break
            await asyncio.sleep(0.05)
        await end(redis, live)
        for _ in range(100):
            if await _finalized(live.event_id):
                break
            await asyncio.sleep(0.05)
        assert await _finalized(live.event_id)
    finally:
        stop.set()
        stats = await asyncio.wait_for(task, timeout=10)
    assert stats.graded == 2 and stats.finalized == 1
    final = await participants(live.event_id)
    assert [final[p].final_rank for p in live.pids] == [1, 2]

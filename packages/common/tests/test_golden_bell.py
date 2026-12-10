"""campus_common.golden_bell: pure helpers + every Lua script against a real Redis.

Redis: a DB reserved for tests (``COMMON_TEST_REDIS_DB``, else 10 + WORKTREE_SLOT % 6 — the
rule Core/Realtime tests use), never the dev DB; each test uses its own random event id and
deletes its keys (no FLUSHDB).
"""

import asyncio
import json
import os
import secrets
import uuid
from collections.abc import AsyncIterator
from urllib.parse import urlsplit, urlunsplit

import pytest
from redis.asyncio import Redis

from campus_common import golden_bell as gb
from campus_common.config import get_settings


def _test_redis_url() -> str:
    base = os.environ.get("REDIS_URL") or get_settings().redis_url.get_secret_value()
    override = os.environ.get("COMMON_TEST_REDIS_DB")
    db = int(override) if override else 10 + get_settings().worktree_slot % 6
    parts = urlsplit(base)
    current = parts.path.strip("/")
    if current.isdigit() and int(current) == db:
        raise RuntimeError("test Redis DB would be the dev DB; set COMMON_TEST_REDIS_DB")
    return urlunsplit((parts.scheme, parts.netloc, f"/{db}", "", ""))


@pytest.fixture
async def redis() -> AsyncIterator[Redis]:
    client = Redis.from_url(_test_redis_url(), decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture
async def event(redis: Redis) -> AsyncIterator[gb.GbKeys]:
    keys = gb.GbKeys(9_000_000 + secrets.randbelow(1_000_000))
    yield keys
    await redis.delete(*keys.expiring_keys(5), keys.dlq)
    await redis.srem(gb.GB_ACTIVE_KEY, str(keys.event_id))


# --- pure helpers ---------------------------------------------------------------------------


def test_keys() -> None:
    k = gb.GbKeys(7)
    assert k.state == "gb:7:state"
    assert k.alive == "gb:7:alive"
    assert k.board == "gb:7:board"
    assert k.answers == "gb:7:answers"
    assert k.broadcast == "gb:7:broadcast"
    assert k.eliminated == "gb:7:eliminated"
    assert k.nick == "gb:7:nick"
    assert k.instances == "gb:7:instances"
    assert k.answer_key == "gb:7:answer_key"
    assert k.dlq == "dlq:gb:7:answers"
    assert k.answered(3) == "gb:7:answered:3"
    assert k.correct(3) == "gb:7:correct:3"
    assert k.dist(3) == "gb:7:dist:3"
    assert k.graded(3) == "gb:7:graded:3"
    assert k.failed(3) == "gb:7:failed:3"
    assert k.stats("rt-a") == "gb:7:stats:rt-a"
    assert gb.ticket_key("abc") == "gb:ticket:abc"
    assert gb.GB_ACTIVE_KEY == "gb:active"
    assert gb.GRADER_GROUP == "gb-grader"
    expiring = k.expiring_keys(2)
    assert len(expiring) == 8 + 2 * 5
    assert "gb:7:failed:2" in expiring and "gb:7:instances" in expiring
    assert "gb:7:answer_key" in expiring
    assert gb.join_rate_identifier(user_id=5) == "u:5"
    assert gb.join_rate_identifier(guest_id="ab-cd") == "g:ab-cd"
    with pytest.raises(ValueError):
        gb.join_rate_identifier()


def test_state_roundtrip_and_phase() -> None:
    state = gb.GbState(
        phase="question",
        seq=2,
        question_count=5,
        time_limit_ms=15_000,
        grace_ms=500,
        opened_ts=1_000,
        deadline_ts=16_000,
        choice_count=3,
        starts_at=20,
        question={"seq": 2, "kind": "choice", "body": "b", "choices": ["a", "b", "c"]},
        reveal=None,
        lost=1,
    )
    raw = state.to_hash()
    assert raw["reveal"] == "" and raw["deadline_ts"] == "16000"
    assert gb.GbState.from_hash(raw) == state
    assert gb.GbState.from_hash({}) is None
    assert state.phase_at(16_000) == "question"
    assert state.phase_at(16_001) == "closed"
    assert state.accepts_answer_at(16_500) and not state.accepts_answer_at(16_501)
    assert not state.revealable_at(16_500) and state.revealable_at(16_501)
    assert gb.GbState(phase="waiting", deadline_ts=5).visible_deadline_ts is None
    assert gb.GbState(phase="reveal", deadline_ts=5).visible_deadline_ts == 5


def test_ticket_codec() -> None:
    t = gb.GbTicket(event_id=3, participant_id=9, role="player")
    assert gb.GbTicket.decode(t.encode()) == t
    host = gb.GbTicket(event_id=3, participant_id=None, role="host")
    assert gb.GbTicket.decode(host.encode()) == host
    for bad in (
        "[]",
        '{"event_id": "3", "participant_id": 1, "role": "player"}',
        '{"event_id": 3, "participant_id": null, "role": "player"}',
        '{"event_id": 3, "participant_id": 1, "role": "host"}',
        '{"event_id": 3, "participant_id": 1, "role": "admin"}',
        '{"event_id": true, "participant_id": 1, "role": "player"}',
    ):
        with pytest.raises(ValueError):
            gb.GbTicket.decode(bad)


def test_answer_message_parse() -> None:
    fields = {
        "kind": "answer",
        "participant_id": "12",
        "seq": "2",
        "answer": "1",
        "answer_id": str(uuid.uuid4()),
        "latency_ms": "1234",
        "received_at": "1700000000000",
        "instance": "rt-a",
    }
    msg = gb.parse_answer_message(fields)
    assert (msg.participant_id, msg.seq, msg.answer, msg.latency_ms) == (12, 2, 1, 1234)
    with pytest.raises(gb.InvalidAnswerMessage) as info:
        gb.parse_answer_message({**fields, "answer": "x"})
    assert (info.value.participant_id, info.value.seq) == (12, 2)
    with pytest.raises(gb.InvalidAnswerMessage) as info:
        gb.parse_answer_message({**fields, "participant_id": "-1"})
    assert info.value.participant_id is None
    with pytest.raises(gb.InvalidAnswerMessage) as info:
        gb.parse_answer_message({**fields, "answer_id": "not-a-uuid"})
    assert (info.value.participant_id, info.value.seq) == (12, 2)
    upper = str(uuid.uuid4()).upper()
    assert gb.parse_answer_message({**fields, "answer_id": upper}).answer_id == upper.lower()
    assert gb.canonical_answer_id(upper.replace("-", "")) == upper.lower()
    assert gb.canonical_answer_id(7) is None and gb.canonical_answer_id("{" + upper + "}") is None


def test_broadcast_codec() -> None:
    raw = gb.Broadcast("reveal", 3).encode()
    assert json.loads(raw) == {"kind": "reveal", "seq": 3}
    assert gb.Broadcast.decode(raw) == gb.Broadcast("reveal", 3)
    for bad in ("x", "[]", '{"kind": "boom", "seq": 1}', '{"kind": "state", "seq": "1"}'):
        assert gb.Broadcast.decode(bad) is None
    assert gb.event_id_of_channel("gb:12:broadcast") == 12
    assert gb.event_id_of_channel("gb:x:broadcast") is None
    assert gb.event_id_of_channel("gb:1:state") is None


def test_score_decode_boundaries() -> None:
    unit = gb.SCORE_UNIT
    assert gb.decode_board_score(None) == (0, 0)
    assert gb.decode_board_score(0) == (0, 0)
    assert gb.decode_board_score(unit) == (1, 0)
    assert gb.decode_board_score(unit - 5_000) == (1, 5_000)
    assert gb.decode_board_score(1) == (1, unit - 1)
    assert gb.decode_board_score(2 * unit - 31_250) == (2, 31_250)
    assert gb.decode_board_score(float(30 * unit - 1_815_000)) == (30, 1_815_000)
    assert gb.board_points(-20) == unit  # clamped (H1 scenario B)
    assert gb.board_points(1_500) == unit - 1_500
    assert gb.board_points(unit * 3) == 1


def test_competition_ranks() -> None:
    unit = gb.SCORE_UNIT
    ranks = gb.competition_ranks(
        [
            ("a", 2 * unit - 100),
            ("b", unit - 50),
            ("c", unit - 50),
            ("d", unit - 80),
            ("e", 0),
            ("f", None),
        ]
    )
    assert ranks == {"a": 1, "b": 2, "c": 2, "d": 4, "e": 5, "f": 5}


def test_answer_index_rules() -> None:
    assert gb.question_choices("ox", None) == ["O", "X"]
    assert gb.answer_index("ox", None, True) == 0
    assert gb.answer_index("ox", ["참", "거짓"], False) == 1
    assert gb.answer_index("choice", ["A", "B", "C"], "C") == 2
    assert gb.answer_index("predict", ["RR", "SJF"], "RR") == 0
    for kind, choices, answer in (
        ("ox", None, "true"),
        ("choice", ["A"], "Z"),
        ("choice", None, "A"),
        ("free", ["A"], "A"),
    ):
        with pytest.raises(ValueError):
            gb.answer_index(kind, choices, answer)


def test_sum_stats_and_distribution() -> None:
    total = gb.sum_instance_stats(
        [
            {"online": "3", "answers_per_sec": "10", "p95_ms": "4"},
            {"online": "2", "answers_per_sec": "1", "p95_ms": "9"},
            {},
        ]
    )
    assert total == {"online": 5, "answers_per_sec": 11, "p95_ms": 9}
    assert gb.distribution_of({"0": "2", "2": "5", "9": "1", "x": "3"}, 3) == [2, 0, 5]


# --- Lua scripts ----------------------------------------------------------------------------


async def _start(redis: Redis, k: gb.GbKeys, *, limit_ms: int = 15_000, grace: int = 500) -> None:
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
        args=[k.event_id, 3, limit_ms, grace, 123, gb.GRADER_GROUP, 1, 0, 2, 1, 3, 1],
    )


async def _join(redis: Redis, k: gb.GbKeys, pid: int) -> list:
    scripts = gb.GbScripts.register(redis)
    ticket = secrets.token_urlsafe(8)
    result = await scripts.join(
        keys=[k.state, k.alive, k.board, k.nick, gb.ticket_key(ticket)],
        args=[pid, f"n{pid}", gb.GbTicket(k.event_id, pid, "player").encode(), 30],
    )
    await redis.delete(gb.ticket_key(ticket))
    return result


async def _next(redis: Redis, k: gb.GbKeys, expected: int, cc: int = 2) -> list:
    scripts = gb.GbScripts.register(redis)
    q = gb.public_question(expected + 1, "choice", "body", ["a", "b", "c"][:cc])
    return await scripts.next(keys=[k.state], args=[expected, gb.dump_json(q), cc])


async def _answer(redis: Redis, k: gb.GbKeys, pid: int, seq: int, answer: int, aid: str) -> list:
    scripts = gb.GbScripts.register(redis)
    return await scripts.answer(
        keys=[k.state, k.alive, k.answered(seq), k.answers, k.dist(seq)],
        args=[pid, seq, answer, aid, "rt-test"],
    )


async def _reveal(redis: Redis, k: gb.GbKeys, seq: int, answer: int) -> list:
    scripts = gb.GbScripts.register(redis)
    return await scripts.reveal(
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
        args=[seq, answer, "설명"],
    )


async def _grade(redis: Redis, k: gb.GbKeys, fields: dict[str, str]) -> list:
    scripts = gb.GbScripts.register(redis)
    msg = gb.parse_answer_message(fields)
    return await scripts.grade(
        keys=[k.graded(msg.seq), k.correct(msg.seq), k.board, k.answer_key],
        args=[msg.participant_id, msg.seq, msg.answer, msg.latency_ms],
    )


async def _expire_deadline(redis: Redis, k: gb.GbKeys) -> None:
    """Move the deadline to the past (deadline + grace < Redis TIME)."""
    now = await gb.redis_time_ms(redis)
    await redis.hset(k.state, mapping={"deadline_ts": now - 10_000, "opened_ts": now - 20_000})


async def test_start_join_next_answer_grade_reveal_end(redis: Redis, event: gb.GbKeys) -> None:
    k = event
    await _start(redis, k)
    state = await gb.read_state(redis, k.event_id)
    assert state is not None and state.phase == "waiting" and state.seq == 0
    assert state.question_count == 3 and state.grace_ms == 500 and state.starts_at == 123
    assert await redis.hgetall(k.answer_key) == {"1": "0", "2": "1", "3": "1"}
    assert await redis.sismember(gb.GB_ACTIVE_KEY, str(k.event_id))
    groups = await redis.xinfo_groups(k.answers)
    assert [g["name"] for g in groups] == [gb.GRADER_GROUP]

    # waiting: first join = survivor, re-join keeps it
    assert await _join(redis, k, 1) == ["ok", 1, "waiting"]
    assert await _join(redis, k, 2) == ["ok", 1, "waiting"]
    assert await _join(redis, k, 1) == ["ok", 1, "waiting"]

    # answer before any question -> closed
    assert await _answer(redis, k, 1, 1, 0, "a") == ["rejected", "closed"]
    assert (await _next(redis, k, 0))[0] == "ok"
    # a first join after the first question = spectator (0 points on the board)
    assert await _join(redis, k, 3) == ["ok", 0, "question"]
    assert await redis.zscore(k.board, "3") == 0

    a1, a2 = str(uuid.uuid4()), str(uuid.uuid4())
    ack = await _answer(redis, k, 1, 1, 0, a1)
    assert ack[0] == "ack" and ack[1] == 1 and ack[2] >= 0
    assert await _answer(redis, k, 1, 1, 0, a1) == ["ack", 0, 0]  # same answer_id: ack again
    assert await _answer(redis, k, 1, 1, 1, "other") == ["rejected", "already_answered"]
    assert await _answer(redis, k, 2, 2, 0, a2) == ["rejected", "stale_seq"]
    assert await _answer(redis, k, 2, 1, 2, a2) == ["rejected", "invalid_answer"]
    assert await _answer(redis, k, 3, 1, 0, "s") == ["rejected", "eliminated"]
    assert (await _answer(redis, k, 2, 1, 1, a2))[0] == "ack"
    assert await redis.hgetall(k.dist(1)) == {"0": "1", "1": "1"}

    # reveal before the deadline -> not_closed; next during question -> wrong_phase
    assert (await _reveal(redis, k, 1, 0))[0] == "not_closed"
    assert (await _next(redis, k, 1))[0] == "wrong_phase"
    await _expire_deadline(redis, k)
    assert await _answer(redis, k, 1, 1, 0, "late") == ["rejected", "closed"]
    assert await _answer(redis, k, 1, 1, 0, a1) == ["ack", 0, 0]  # accepted resend
    # nothing graded yet -> grading_pending with the count
    assert await _reveal(redis, k, 1, 0) == ["grading_pending", "question", 1, 2]

    entries = await redis.xrange(k.answers)
    assert len(entries) == 2
    for _id, fields in entries:
        assert fields["kind"] == "answer" and fields["instance"] == "rt-test"
        graded = await _grade(redis, k, fields)
        assert graded[0] == 1
        assert await _grade(redis, k, fields) == [0, graded[1]]  # idempotent
    assert await redis.smembers(k.correct(1)) == {"1"}
    score, latency = gb.decode_board_score(await redis.zscore(k.board, "1"))
    assert score == 1 and latency == int(entries[0][1]["latency_ms"])
    assert await redis.zscore(k.board, "2") == 0

    ok = await _reveal(redis, k, 1, 0)
    assert ok[0] == "ok"
    reveal = json.loads(ok[1])
    assert reveal == {
        "seq": 1,
        "answer": 0,
        "explanation": "설명",
        "distribution": [1, 1],
        "answered": 2,
        "correct": 1,
        "eliminated": 1,
        "alive": 1,
    }
    assert await redis.smembers(k.alive) == {"1"}
    assert await redis.hgetall(k.eliminated) == {"2": "1"}
    assert (await _reveal(redis, k, 1, 0))[0] == "wrong_phase"  # second reveal
    state = await gb.read_state(redis, k.event_id)
    assert state is not None and state.phase == "reveal" and state.reveal == reveal

    # end from reveal -> kind=end appended; a second end -> wrong_phase
    scripts = gb.GbScripts.register(redis)
    assert await scripts.end(keys=[k.state, k.answers]) == ["ok", 1, "reveal"]
    assert (await scripts.end(keys=[k.state, k.answers]))[0] == "wrong_phase"
    last = (await redis.xrevrange(k.answers, count=1))[0][1]
    assert last == {"kind": "end"}
    assert await _join(redis, k, 4) == ["ended"]


async def test_concurrent_next_and_reveal_only_one_wins(redis: Redis, event: gb.GbKeys) -> None:
    k = event
    await _start(redis, k)
    results = await asyncio.gather(*(_next(redis, k, 0) for _ in range(5)))
    assert sorted(r[0] for r in results) == ["ok"] + ["wrong_phase"] * 4
    await _expire_deadline(redis, k)
    results = await asyncio.gather(*(_reveal(redis, k, 1, 0) for _ in range(5)))
    assert sorted(r[0] for r in results) == ["ok"] + ["wrong_phase"] * 4


async def test_failed_answers_unblock_reveal_and_count_as_lost(
    redis: Redis, event: gb.GbKeys
) -> None:
    k = event
    await _start(redis, k)
    for pid in (1, 2):
        await _join(redis, k, pid)
    await _next(redis, k, 0)
    for pid in (1, 2):
        assert (await _answer(redis, k, pid, 1, 0, str(uuid.uuid4())))[0] == "ack"
    entries = await redis.xrange(k.answers)
    await _grade(redis, k, entries[0][1])
    scripts = gb.GbScripts.register(redis)
    # graded answers never move to failed; the ungraded one does
    assert await scripts.fail(keys=[k.graded(1), k.failed(1)], args=["1"]) == 0
    assert await scripts.fail(keys=[k.graded(1), k.failed(1)], args=["2"]) == 1
    await _expire_deadline(redis, k)
    ok = await _reveal(redis, k, 1, 0)
    assert ok[0] == "ok"
    state = await gb.read_state(redis, k.event_id)
    assert state is not None and state.lost == 1


async def test_end_during_question_and_missing_state(redis: Redis, event: gb.GbKeys) -> None:
    k = event
    scripts = gb.GbScripts.register(redis)
    assert await scripts.end(keys=[k.state, k.answers]) == ["missing"]
    assert (await _next(redis, k, 0)) == ["missing"]
    await _start(redis, k)
    await _next(redis, k, 0)
    assert await scripts.end(keys=[k.state, k.answers]) == ["ok", 1, "question"]
    state = await gb.read_state(redis, k.event_id)
    assert state is not None and state.phase == "ended" and state.deadline_ts is None


async def test_no_more_questions(redis: Redis, event: gb.GbKeys) -> None:
    k = event
    await _start(redis, k)
    await redis.hset(k.state, mapping={"phase": "reveal", "seq": 3})
    assert await _next(redis, k, 3) == ["no_more_questions", "reveal", 3]


async def test_stats_script_window(redis: Redis, event: gb.GbKeys) -> None:
    k = event
    scripts = gb.GbScripts.register(redis)
    await redis.zadd(k.instances, {"rt-old": 1})
    members = await scripts.stats(
        keys=[k.instances, k.stats("rt-a")], args=["rt-a", 10_000, 10_000, 4, 2, 7]
    )
    assert members == ["rt-a"]
    assert await redis.hgetall(k.stats("rt-a")) == {
        "online": "4",
        "answers_per_sec": "2",
        "p95_ms": "7",
    }
    assert 0 < await redis.pttl(k.stats("rt-a")) <= 10_000
    await redis.delete(k.stats("rt-a"))

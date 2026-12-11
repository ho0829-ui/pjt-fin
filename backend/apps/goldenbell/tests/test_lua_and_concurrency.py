from __future__ import annotations

import asyncio
import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connection

from apps.common.exceptions import Conflict
from apps.common.redis import close_async_redis, get_async_redis, get_redis
from apps.goldenbell import redis_lua as gb
from apps.goldenbell import services
from apps.goldenbell.models import GbEventStatus


def _start_lua_event(
    event_id: int,
    *,
    question_count: int = 3,
    time_limit_ms: int = 10_000,
    grace_ms: int = 500,
    answers: dict[int, int] | None = None,
) -> gb.GbKeys:
    client = get_redis()
    keys = gb.GbKeys(event_id)
    scripts = gb.GbScripts.register(client)
    ans_map = answers or {1: 1, 2: 0, 3: 2}
    pairs: list[str] = []
    for seq, ans_idx in ans_map.items():
        pairs.extend([str(seq), str(ans_idx)])
    res = scripts.start(
        keys=[
            keys.state,
            keys.answer_key,
            keys.alive,
            keys.board,
            keys.nick,
            keys.eliminated,
            keys.instances,
        ],
        args=[str(question_count), str(time_limit_ms), str(grace_ms), "1700000000000", *pairs],
    )
    assert res == "ok"
    return keys


def test_lua_start_next_cas_and_redis_time() -> None:
    client = get_redis()
    scripts = gb.GbScripts.register(client)
    k = _start_lua_event(9001, question_count=2, time_limit_ms=5000, grace_ms=500)

    assert client.hget(k.answer_key, "1") == "1"
    assert client.hget(k.answer_key, "2") == "0"

    q1 = gb.dump_json(gb.public_question(1, "choice", "Q1?", ["A", "B", "C"]))
    before = gb.redis_time_ms(client)
    r1 = scripts.next(keys=[k.state], args=["0", q1, "3"])
    after = gb.redis_time_ms(client)
    assert r1[0] == "ok"
    assert int(r1[1]) == 1
    opened_ts, deadline_ts = int(r1[2]), int(r1[3])
    assert before <= opened_ts <= after
    assert deadline_ts == opened_ts + 5000

    # Overlapping/duplicate second next with expected_seq=0 is refused.
    r_dup = scripts.next(keys=[k.state], args=["0", q1, "3"])
    assert r_dup[0] == "wrong_phase"

    # Next cannot run while in `question` phase.
    r_while_q = scripts.next(keys=[k.state], args=["1", q1, "3"])
    assert r_while_q[0] == "wrong_phase"


def test_lua_answer_rules_resend_grace_boundary_and_scoring() -> None:
    client = get_redis()
    scripts = gb.GbScripts.register(client)
    k = _start_lua_event(9002, question_count=2, time_limit_ms=10_000, grace_ms=500)

    # Join p1 (survivor) and p2 (will be eliminated) in waiting
    for pid, nick in (("11", "alice"), ("12", "bob")):
        j = scripts.join(
            keys=[k.state, k.alive, k.board, k.nick, gb.ticket_key(f"t-{pid}")],
            args=[pid, nick, "{}", "30"],
        )
        assert j[0] == "ok" and int(j[1]) == 1

    # Submitting in waiting phase -> rejected closed
    aid0 = str(uuid.uuid4())
    r_wait = scripts.answer(
        keys=[
            k.state,
            k.alive,
            k.answered(1),
            k.correct(1),
            k.dist(1),
            k.ans(1),
            k.answer_key,
        ],
        args=["11", "1", "1", aid0],
    )
    assert r_wait == ["rejected", "closed"]

    # Advance to question 1 (correct answer = 1)
    q1 = gb.dump_json(gb.public_question(1, "choice", "Q1?", ["A", "B", "C"]))
    scripts.next(keys=[k.state], args=["0", q1, "3"])

    # Late joiner p3 during question phase -> spectator (alive=0) -> rejected eliminated
    j3 = scripts.join(
        keys=[k.state, k.alive, k.board, k.nick, gb.ticket_key("t-13")],
        args=["13", "spectator", "{}", "30"],
    )
    assert j3[0] == "ok" and int(j3[1]) == 0
    r_elim = scripts.answer(
        keys=[
            k.state,
            k.alive,
            k.answered(1),
            k.correct(1),
            k.dist(1),
            k.ans(1),
            k.answer_key,
        ],
        args=["13", "1", "1", str(uuid.uuid4())],
    )
    assert r_elim == ["rejected", "eliminated"]

    # stale_seq
    r_stale = scripts.answer(
        keys=[
            k.state,
            k.alive,
            k.answered(2),
            k.correct(2),
            k.dist(2),
            k.ans(2),
            k.answer_key,
        ],
        args=["11", "2", "1", str(uuid.uuid4())],
    )
    assert r_stale == ["rejected", "stale_seq"]

    # invalid_answer (-1 and >= choice_count)
    for bad_idx in ("-1", "3"):
        r_bad = scripts.answer(
            keys=[
                k.state,
                k.alive,
                k.answered(1),
                k.correct(1),
                k.dist(1),
                k.ans(1),
                k.answer_key,
            ],
            args=["11", "1", bad_idx, str(uuid.uuid4())],
        )
        assert r_bad == ["rejected", "invalid_answer"]

    # Correct answer from p1 -> ack (new=1), correct+dist+ans updated; board stays 0 until reveal
    aid1 = str(uuid.uuid4())
    r_ok = scripts.answer(
        keys=[
            k.state,
            k.alive,
            k.answered(1),
            k.correct(1),
            k.dist(1),
            k.ans(1),
            k.answer_key,
        ],
        args=["11", "1", "1", aid1],
    )
    assert r_ok[0] == "ack" and int(r_ok[1]) == 1 and int(r_ok[3]) == 1
    assert client.sismember(k.correct(1), "11")
    assert client.zscore(k.board, "11") == 0.0
    rec11 = json.loads(client.hget(k.ans(1), "11"))
    assert rec11["is_correct"] is True and rec11["answer"] == 1 and rec11["answer_id"] == aid1

    # Resend with same answer_id -> ack (new=0)
    r_resend = scripts.answer(
        keys=[
            k.state,
            k.alive,
            k.answered(1),
            k.correct(1),
            k.dist(1),
            k.ans(1),
            k.answer_key,
        ],
        args=["11", "1", "1", aid1],
    )
    assert r_resend[0] == "ack" and int(r_resend[1]) == 0

    # Different answer_id from same participant -> already_answered
    r_again = scripts.answer(
        keys=[
            k.state,
            k.alive,
            k.answered(1),
            k.correct(1),
            k.dist(1),
            k.ans(1),
            k.answer_key,
        ],
        args=["11", "1", "0", str(uuid.uuid4())],
    )
    assert r_again == ["rejected", "already_answered"]

    # Deadline + grace boundary: set deadline_ts so now_ms == deadline_ts + grace_ms - 50 (accepted)
    now = gb.redis_time_ms(client)
    client.hset(k.state, "deadline_ts", str(now - 450))  # deadline + 500 = now + 50
    aid2 = str(uuid.uuid4())
    r_in_grace = scripts.answer(
        keys=[
            k.state,
            k.alive,
            k.answered(1),
            k.correct(1),
            k.dist(1),
            k.ans(1),
            k.answer_key,
        ],
        args=["12", "1", "0", aid2],  # wrong answer
    )
    assert r_in_grace[0] == "ack" and int(r_in_grace[1]) == 1 and int(r_in_grace[3]) == 0
    assert client.zscore(k.board, "12") == 0.0
    assert gb.distribution_of(client.hgetall(k.dist(1)), 3) == [1, 1, 0]

    # Past deadline + grace by 1ms -> rejected closed (for new answer), resend still acks!
    now2 = gb.redis_time_ms(client)
    client.hset(k.state, "deadline_ts", str(now2 - 501))
    client.sadd(k.alive, "14")
    r_past = scripts.answer(
        keys=[
            k.state,
            k.alive,
            k.answered(1),
            k.correct(1),
            k.dist(1),
            k.ans(1),
            k.answer_key,
        ],
        args=["14", "1", "1", str(uuid.uuid4())],
    )
    assert r_past == ["rejected", "closed"]
    r_resend_past = scripts.answer(
        keys=[
            k.state,
            k.alive,
            k.answered(1),
            k.correct(1),
            k.dist(1),
            k.ans(1),
            k.answer_key,
        ],
        args=["11", "1", "1", aid1],
    )
    assert r_resend_past[0] == "ack" and int(r_resend_past[1]) == 0

    # After reveal, p1's score & latency are committed to board (M1)
    rev = scripts.reveal(
        keys=[
            k.state,
            k.alive,
            k.eliminated,
            k.answered(1),
            k.correct(1),
            k.dist(1),
            k.board,
            k.ans(1),
        ],
        args=["1", "1", "해설"],
    )
    assert rev[0] == "ok"
    score11, lat11 = gb.decode_board_score(client.zscore(k.board, "11"))
    assert score11 == 1 and lat11 == int(r_ok[2])
    assert client.zscore(k.board, "12") == 0.0


def test_lua_reveal_and_end_from_all_phases() -> None:
    client = get_redis()
    scripts = gb.GbScripts.register(client)

    # Reveal checks: not_closed, wrong_phase, elimination, then end from reveal
    k = _start_lua_event(9003, question_count=2, time_limit_ms=5000, grace_ms=500)
    for pid in ("1", "2", "3"):
        scripts.join(
            keys=[k.state, k.alive, k.board, k.nick, gb.ticket_key(f"rv-{pid}")],
            args=[pid, f"u{pid}", "{}", "30"],
        )
    # Reveal in waiting -> wrong_phase
    assert (
        scripts.reveal(
            keys=[
                k.state,
                k.alive,
                k.eliminated,
                k.answered(1),
                k.correct(1),
                k.dist(1),
                k.board,
                k.ans(1),
            ],
            args=["1", "1", "해설"],
        )[0]
        == "wrong_phase"
    )

    q1 = gb.dump_json(gb.public_question(1, "choice", "Q1?", ["A", "B"]))
    scripts.next(keys=[k.state], args=["0", q1, "2"])

    # Only pid 1 answers correctly
    scripts.answer(
        keys=[
            k.state,
            k.alive,
            k.answered(1),
            k.correct(1),
            k.dist(1),
            k.ans(1),
            k.answer_key,
        ],
        args=["1", "1", "1", str(uuid.uuid4())],
    )

    # Before deadline + grace -> not_closed
    assert (
        scripts.reveal(
            keys=[
                k.state,
                k.alive,
                k.eliminated,
                k.answered(1),
                k.correct(1),
                k.dist(1),
                k.board,
                k.ans(1),
            ],
            args=["1", "1", "해설"],
        )[0]
        == "not_closed"
    )

    # Move deadline past grace -> reveal commits score & eliminates pid 2 and 3
    now = gb.redis_time_ms(client)
    client.hset(k.state, "deadline_ts", str(now - 600))
    rev = scripts.reveal(
        keys=[
            k.state,
            k.alive,
            k.eliminated,
            k.answered(1),
            k.correct(1),
            k.dist(1),
            k.board,
            k.ans(1),
        ],
        args=["1", "1", "해설"],
    )
    assert rev[0] == "ok"
    payload = json.loads(rev[1])
    assert payload["correct"] == 1
    assert payload["eliminated"] == 2
    assert payload["alive"] == 1
    assert client.hget(k.eliminated, "2") == "1"
    assert client.hget(k.eliminated, "3") == "1"
    assert client.hget(k.eliminated, "1") is None
    assert gb.decode_board_score(client.zscore(k.board, "1"))[0] == 1

    # End from reveal (does not double-score seq 1 thanks to scored_seq)
    end_r = gb.run_end_lua(client, 9003)
    assert end_r == ["ok", 1, "reveal"]
    assert gb.decode_board_score(client.zscore(k.board, "1"))[0] == 1
    # Second end -> wrong_phase
    assert gb.run_end_lua(client, 9003)[0] == "wrong_phase"

    # End from waiting
    _start_lua_event(9004)
    assert gb.run_end_lua(client, 9004) == ["ok", 0, "waiting"]

    # End from question (safety valve: scores already-graded correct answer once)
    k_q = _start_lua_event(9005)
    scripts.join(
        keys=[k_q.state, k_q.alive, k_q.board, k_q.nick, gb.ticket_key("qend-1")],
        args=["1", "u1", "{}", "30"],
    )
    scripts.next(keys=[k_q.state], args=["0", q1, "2"])
    scripts.answer(
        keys=[
            k_q.state,
            k_q.alive,
            k_q.answered(1),
            k_q.correct(1),
            k_q.dist(1),
            k_q.ans(1),
            k_q.answer_key,
        ],
        args=["1", "1", "1", str(uuid.uuid4())],
    )
    assert client.zscore(k_q.board, "1") == 0.0
    assert gb.run_end_lua(client, 9005) == ["ok", 1, "question"]
    assert gb.decode_board_score(client.zscore(k_q.board, "1"))[0] == 1
    assert client.hget(k_q.state, "scored_seq") == "1"


def test_board_score_decoding_and_competition_ranks() -> None:
    z1 = gb.board_points(1200) + gb.board_points(800)
    assert gb.decode_board_score(z1) == (2, 2000)
    assert gb.decode_board_score(0) == (0, 0)
    assert gb.decode_board_score(None) == (0, 0)

    ranks = gb.competition_ranks([("a", z1), ("b", z1), ("c", gb.board_points(500)), ("d", 0)])
    assert ranks == {"a": 1, "b": 1, "c": 3, "d": 4}


def test_concurrent_same_participant_different_answer_ids_accepts_only_one() -> None:
    client = get_redis()
    scripts = gb.GbScripts.register(client)
    k = _start_lua_event(9006, question_count=1, time_limit_ms=10_000, grace_ms=500)
    scripts.join(
        keys=[k.state, k.alive, k.board, k.nick, gb.ticket_key("c-1")],
        args=["50", "solo", "{}", "30"],
    )
    q1 = gb.dump_json(gb.public_question(1, "choice", "Q1?", ["A", "B"]))
    scripts.next(keys=[k.state], args=["0", q1, "2"])

    def _submit(_idx: int) -> str:
        c = get_redis()
        s = gb.GbScripts.register(c)
        res = s.answer(
            keys=[
                k.state,
                k.alive,
                k.answered(1),
                k.correct(1),
                k.dist(1),
                k.ans(1),
                k.answer_key,
            ],
            args=["50", "1", "1", str(uuid.uuid4())],
        )
        return str(res[0])

    with ThreadPoolExecutor(max_workers=20) as pool:
        outcomes = list(pool.map(_submit, range(20)))

    assert outcomes.count("ack") == 1
    assert outcomes.count("rejected") == 19
    assert client.hlen(k.answered(1)) == 1
    assert client.scard(k.correct(1)) == 1
    assert client.zscore(k.board, "50") == 0.0
    now = gb.redis_time_ms(client)
    client.hset(k.state, "deadline_ts", str(now - 600))
    assert (
        scripts.reveal(
            keys=[
                k.state,
                k.alive,
                k.eliminated,
                k.answered(1),
                k.correct(1),
                k.dist(1),
                k.board,
                k.ans(1),
            ],
            args=["1", "1", "해설"],
        )[0]
        == "ok"
    )
    assert gb.decode_board_score(client.zscore(k.board, "50"))[0] == 1


@pytest.mark.asyncio
async def test_concurrent_200_participants_async_answers_match_totals() -> None:
    try:
        aclient = get_async_redis()
        scripts = gb.GbScripts.register(aclient)
        k = gb.GbKeys(9007)
        await scripts.start(
            keys=[
                k.state,
                k.answer_key,
                k.alive,
                k.board,
                k.nick,
                k.eliminated,
                k.instances,
            ],
            args=["1", "15000", "500", "1700000000000", "1", "0"],
        )
        pids = list(range(1, 201))
        await asyncio.gather(
            *(
                scripts.join(
                    keys=[k.state, k.alive, k.board, k.nick, gb.ticket_key(f"p200-{pid}")],
                    args=[str(pid), f"p{pid}", "{}", "30"],
                )
                for pid in pids
            )
        )
        q1 = gb.dump_json(gb.public_question(1, "choice", "Q?", ["A", "B", "C", "D"]))
        await scripts.next(keys=[k.state], args=["0", q1, "4"])

        # Even pids answer 0 (correct), odd pids answer (pid % 3) + 1 (wrong)
        async def _send(pid: int) -> list:
            choice = 0 if pid % 2 == 0 else (pid % 3) + 1
            return await scripts.answer(
                keys=[
                    k.state,
                    k.alive,
                    k.answered(1),
                    k.correct(1),
                    k.dist(1),
                    k.ans(1),
                    k.answer_key,
                ],
                args=[str(pid), "1", str(choice), str(uuid.uuid4())],
            )

        results = await asyncio.gather(*(_send(pid) for pid in pids))
        assert all(r[0] == "ack" and int(r[1]) == 1 for r in results)

        dist = gb.distribution_of(await aclient.hgetall(k.dist(1)), 4)
        assert sum(dist) == 200
        assert dist[0] == 100
        assert await aclient.scard(k.correct(1)) == 100
        assert await aclient.hlen(k.ans(1)) == 200
    finally:
        await close_async_redis()


@pytest.mark.django_db(transaction=True)
def test_concurrent_start_two_events_allows_only_one_live_another_live() -> None:
    ev1 = services.create_demo_event(questions_count=2, time_limit_sec=10, title="회차1")
    ev2 = services.create_demo_event(questions_count=2, time_limit_sec=10, title="회차2")

    def _start(eid: int) -> str:
        try:
            services.start_event(eid)
            return "ok"
        except Conflict as exc:
            return str(exc.details.get("reason", "conflict"))
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(_start, [ev1.id, ev2.id]))

    assert outcomes.count("ok") == 1
    assert outcomes.count("another_live") == 1
    ev1.refresh_from_db()
    ev2.refresh_from_db()
    assert [ev1.status, ev2.status].count(GbEventStatus.LIVE) == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_next_reveal_end_only_one_transition_wins() -> None:
    ev = services.create_demo_event(questions_count=2, time_limit_sec=10, title="CAS 경합")
    services.start_event(ev.id)

    # Parallel next calls from waiting -> only 1 succeeds
    def _next(_idx: int) -> str:
        try:
            services.next_question(ev.id)
            return "ok"
        except Conflict:
            return "conflict"
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=6) as pool:
        next_outcomes = list(pool.map(_next, range(6)))
    assert next_outcomes.count("ok") == 1

    # Expire deadline + grace then race reveal vs end -> only 1 succeeds
    client = get_redis()
    now = gb.redis_time_ms(client)
    client.hset(gb.GbKeys(ev.id).state, "deadline_ts", str(now - 600))

    def _race(action: str) -> str:
        try:
            if action == "reveal":
                services.reveal_question(ev.id)
            else:
                services.end_event(ev.id)
            return action
        except Conflict:
            return "conflict"
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        race_outcomes = list(pool.map(_race, ["reveal", "reveal", "end", "end"]))
    # At most 1 reveal can win, and exactly 1 end wins (from question or after reveal).
    assert race_outcomes.count("reveal") <= 1
    assert race_outcomes.count("end") == 1
    assert gb.read_state(client, ev.id).phase == gb.Phase.ENDED

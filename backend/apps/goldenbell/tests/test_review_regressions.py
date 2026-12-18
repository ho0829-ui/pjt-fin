"""Regression tests for PR #36 review findings (M1, M2, L1-L6, L9, L10, N1)."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import threading
import uuid
from collections import Counter
from datetime import timedelta
from io import StringIO
from typing import Any
from unittest import mock

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, OperationalError, connection
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.common.exceptions import ApiError
from apps.common.redis import close_async_redis, get_async_redis, get_redis
from apps.common.time import utc_now
from apps.goldenbell import consumers as consumers_mod
from apps.goldenbell import hub as hub_mod
from apps.goldenbell import redis_lua as gb
from apps.goldenbell import services
from apps.goldenbell.hub import GoldenBellHub, hub
from apps.goldenbell.models import GbAnswer, GbEvent, GbEventStatus, GbParticipant
from apps.goldenbell.tasks import finalize_event_task
from config.asgi import application

PW = "Passw0rd" + secrets.token_hex(4)


def _ws_headers() -> list[tuple[bytes, bytes]]:
    return [(b"origin", settings.DOMAIN.encode("ascii"))]


def _make_user(nick: str, role: str = UserRole.USER) -> User:
    return User.objects.create_user(
        email=f"{nick}@example.com",
        password=PW,
        nickname=nick,
        role=role,
    )


def _force_close(event_id: int) -> None:
    c = get_redis()
    now = gb.redis_time_ms(c)
    c.hset(gb.GbKeys(event_id).state, "deadline_ts", str(now - 6000))


def _submit_lua_answer(event_id: int, pid: int, seq: int, choice: int) -> list[Any]:
    c = get_redis()
    k = gb.GbKeys(event_id)
    s = gb.GbScripts.register(c)
    return list(
        s.answer(
            keys=[
                k.state,
                k.alive,
                k.answered(seq),
                k.correct(seq),
                k.dist(seq),
                k.ans(seq),
                k.answer_key,
            ],
            args=[str(pid), str(seq), str(choice), str(uuid.uuid4())],
        )
    )


async def _drain(comm: WebsocketCommunicator, timeout: float = 0.25) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    while True:
        if await comm.receive_nothing(timeout=timeout):
            return frames
        frame = await comm.receive_output()
        frames.append(frame)
        if frame["type"] == "websocket.close":
            return frames


def _frame_types(frames: list[dict[str, Any]]) -> list[str]:
    out: list[str] = []
    for f in frames:
        if f["type"] == "websocket.send":
            out.append(json.loads(f["text"])["type"])
        elif f["type"] == "websocket.close":
            out.append(f"close:{f.get('code')}")
    return out


# ------------------------------------------------------------------ M1: Pre-reveal answer oracle


@pytest.mark.django_db(transaction=True)
def test_m1_colluding_players_see_no_board_diff_before_reveal_and_question_end_scores_once() -> (
    None
):
    ev = services.create_demo_event(questions_count=2, title="m1-oracle")
    services.start_event(ev.id)
    pids = []
    for i in range(3):
        joined, _ = services.join_event(event_id=ev.id, principal=_make_user(f"orc{i}"))
        pids.append(joined["participant"]["id"])

    services.next_question(ev.id)
    q1 = ev.questions.get(seq=1)
    choice_count = len(q1.choices)
    # 3 colluding survivors pick distinct choices (wrapping if OX)
    chosen = [i % choice_count for i in range(3)]
    for pid, choice in zip(pids, chosen, strict=True):
        res = _submit_lua_answer(ev.id, pid, 1, choice)
        assert res[0] == "ack" and int(res[1]) == 1

    # Before reveal: board scores are ALL 0 regardless of who picked the correct answer
    c = get_redis()
    k = gb.GbKeys(ev.id)
    pre_scores = [gb.decode_board_score(c.zscore(k.board, str(pid)))[0] for pid in pids]
    assert pre_scores == [0, 0, 0]

    # After reveal: scores & ranks reflect Q1 correctness accurately
    _force_close(ev.id)
    services.reveal_question(ev.id)
    post_scores = [gb.decode_board_score(c.zscore(k.board, str(pid)))[0] for pid in pids]
    expected = [1 if ch == q1.answer else 0 for ch in chosen]
    assert post_scores == expected
    assert c.hget(k.state, "scored_seq") == "1"

    # Question-phase end safety valve: commits Q2 score exactly once
    services.next_question(ev.id)
    q2 = ev.questions.get(seq=2)
    survivor_pid = pids[chosen.index(q1.answer)]
    res2 = _submit_lua_answer(ev.id, survivor_pid, 2, q2.answer)
    assert res2[0] == "ack"
    # Before end, score is still 1 (last revealed round)
    assert gb.decode_board_score(c.zscore(k.board, str(survivor_pid)))[0] == 1

    services.end_event(ev.id)
    assert gb.decode_board_score(c.zscore(k.board, str(survivor_pid)))[0] == 2
    assert c.hget(k.state, "scored_seq") == "2"
    # Re-running END_LUA cannot score seq 2 a second time
    assert gb.run_end_lua(c, ev.id)[0] == "wrong_phase"
    assert gb.decode_board_score(c.zscore(k.board, str(survivor_pid)))[0] == 2


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_m1_l4_ws_reconnect_score_unchanged_before_reveal_and_sends_board() -> None:
    try:
        ev = await sync_to_async(services.create_demo_event)(questions_count=2, title="m1-ws")
        await sync_to_async(services.start_event)(ev.id)
        ua = await sync_to_async(_make_user)("m1wsa")
        ub = await sync_to_async(_make_user)("m1wsb")
        ja, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=ua)
        jb, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=ub)

        ca = WebsocketCommunicator(application, ja["ws_path"], headers=_ws_headers())
        cb = WebsocketCommunicator(application, jb["ws_path"], headers=_ws_headers())
        assert (await ca.connect())[0] and (await cb.connect())[0]
        await _drain(ca)
        await _drain(cb)

        q1_ans = await sync_to_async(lambda: ev.questions.get(seq=1).answer)()
        wrong_ans = 1 if q1_ans == 0 else 0
        await sync_to_async(services.next_question)(ev.id)
        await _drain(ca)
        await _drain(cb)

        await ca.send_json_to(
            {"type": "answer", "seq": 1, "answer": q1_ans, "answer_id": str(uuid.uuid4())}
        )
        await cb.send_json_to(
            {"type": "answer", "seq": 1, "answer": wrong_ans, "answer_id": str(uuid.uuid4())}
        )
        assert _frame_types(await _drain(ca)) == ["ack"]
        assert _frame_types(await _drain(cb)) == ["ack"]
        await ca.disconnect()
        await cb.disconnect()

        # Reconnect while still in `question` phase -> state + question + board (L4), score=0 (M1)
        for u in (ua, ub):
            j_re, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
            comm = WebsocketCommunicator(application, j_re["ws_path"], headers=_ws_headers())
            assert (await comm.connect())[0]
            try:
                frames = await _drain(comm)
                assert _frame_types(frames) == ["state", "question", "board"]
                st = json.loads(frames[0]["text"])
                brd = json.loads(frames[2]["text"])
                assert st["phase"] == "question"
                assert st["me"]["score"] == 0
                assert brd["me"]["score"] == 0 and brd["me"]["rank"] == 1
            finally:
                await comm.disconnect()

        # Reveal -> A score=1 rank=1, B score=0 rank=2
        _force_close(ev.id)
        await sync_to_async(services.reveal_question)(ev.id)

        # Next Q2 -> A answers Q2 correctly -> reconnect still shows Q1 revealed score (1, not 2)
        q2_ans = await sync_to_async(lambda: ev.questions.get(seq=2).answer)()
        await sync_to_async(services.next_question)(ev.id)
        ja2, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=ua)
        ca2 = WebsocketCommunicator(application, ja2["ws_path"], headers=_ws_headers())
        assert (await ca2.connect())[0]
        f2 = await _drain(ca2)
        assert _frame_types(f2) == ["state", "question", "board"]
        assert json.loads(f2[0]["text"])["me"]["score"] == 1
        await ca2.send_json_to(
            {"type": "answer", "seq": 2, "answer": q2_ans, "answer_id": str(uuid.uuid4())}
        )
        assert _frame_types(await _drain(ca2)) == ["ack"]
        await ca2.disconnect()

        ja3, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=ua)
        ca3 = WebsocketCommunicator(application, ja3["ws_path"], headers=_ws_headers())
        assert (await ca3.connect())[0]
        f3 = await _drain(ca3)
        assert _frame_types(f3) == ["state", "question", "board"]
        assert json.loads(f3[0]["text"])["me"]["score"] == 1
        await ca3.disconnect()
    finally:
        await close_async_redis()


# ------------------------------------------------------------------ M2: end DB failure recovery


@pytest.mark.django_db(transaction=True)
def test_m2_end_db_failure_recovery_missing_state_and_beat_rescue() -> None:
    # 1. END_LUA succeeds, DB UPDATE raises OperationalError -> retry end_event recovers!
    ev = services.create_demo_event(questions_count=2, title="m2-stuck")
    services.start_event(ev.id)
    services.join_event(event_id=ev.id, principal=_make_user("m2u1"))

    real_filter = GbEvent.objects.filter
    calls = {"n": 0}

    class _BoomQS:
        def update(self, **kw: Any) -> int:
            raise OperationalError("simulated DB blip")

    def flaky_filter(*a: Any, **kw: Any) -> Any:
        if "pk" in kw and calls["n"] == 0:
            calls["n"] += 1
            return _BoomQS()
        return real_filter(*a, **kw)

    with mock.patch.object(GbEvent.objects, "filter", side_effect=flaky_filter):
        with pytest.raises(OperationalError):
            services.end_event(ev.id)

    ev.refresh_from_db()
    assert ev.status == GbEventStatus.LIVE
    assert gb.read_state(get_redis(), ev.id).phase == gb.Phase.ENDED

    # Retry end_event recovers DB status=ended + finalizes + frees single-live UNIQUE
    recovered = services.end_event(ev.id)
    assert recovered["status"] == GbEventStatus.ENDED
    ev.refresh_from_db()
    assert ev.status == GbEventStatus.ENDED and ev.finalized_at is not None

    # Normal post-end retry is still 409 not_live (non-idempotent preserved)
    with pytest.raises(ApiError) as ei:
        services.end_event(ev.id)
    assert ei.value.status_code == 409 and ei.value.details.get("reason") == "not_live"

    # Another event can now start cleanly (no another_live deadlock)
    ev2 = services.create_demo_event(questions_count=1, title="m2-other")
    services.start_event(ev2.id)

    # 2. Redis state missing while DB is live -> end_event recovers!
    get_redis().delete(gb.GbKeys(ev2.id).state)
    res2 = services.end_event(ev2.id)
    assert res2["status"] == GbEventStatus.ENDED
    ev2.refresh_from_db()
    assert ev2.status == GbEventStatus.ENDED and ev2.finalized_at is not None

    # 3. Beat refinalize_stale_events rescues stuck-live events (>1m old, Redis ended or missing)
    ev3 = services.create_demo_event(questions_count=1, title="m2-beat")
    services.start_event(ev3.id)
    gb.run_end_lua(get_redis(), ev3.id)  # Redis ended, DB still live
    GbEvent.objects.filter(pk=ev3.id).update(updated_at=utc_now() - timedelta(minutes=2))
    enqueued = services.refinalize_stale_events(stale_after_sec=60)
    assert enqueued == 1
    ev3.refresh_from_db()
    assert ev3.status == GbEventStatus.ENDED and ev3.finalized_at is not None


# ------------------------------------------------------------------ L1: gb_finalize live guard


@pytest.mark.django_db(transaction=True)
def test_l1_finalize_and_cli_refuse_live_event_and_repair_flag_recovers() -> None:
    ev = services.create_demo_event(questions_count=2, title="l1-live")
    services.start_event(ev.id)
    u = _make_user("l1u1")
    joined, _ = services.join_event(event_id=ev.id, principal=u)
    services.next_question(ev.id)
    q1 = ev.questions.get(seq=1)
    _submit_lua_answer(ev.id, joined["participant"]["id"], 1, q1.answer)

    with pytest.raises(ApiError) as ei:
        services.finalize_event(ev.id)
    assert ei.value.status_code == 409 and ei.value.details.get("reason") == "not_ended"

    with pytest.raises(CommandError, match="--repair"):
        call_command("gb_finalize", str(ev.id))

    ev.refresh_from_db()
    assert ev.status == GbEventStatus.LIVE and ev.finalized_at is None
    assert gb.read_state(get_redis(), ev.id).phase == gb.Phase.QUESTION
    assert get_redis().ttl(gb.GbKeys(ev.id).state) == -1

    # Explicit --repair ends Redis + marks DB ended + persists answers & ranks + sets TTL
    out = StringIO()
    call_command("gb_finalize", str(ev.id), "--repair", stdout=out)
    assert f"event={ev.id}" in out.getvalue()
    ev.refresh_from_db()
    assert ev.status == GbEventStatus.ENDED and ev.finalized_at is not None
    assert gb.read_state(get_redis(), ev.id).phase == gb.Phase.ENDED
    assert 0 < get_redis().ttl(gb.GbKeys(ev.id).state) <= gb.EVENT_TTL_SEC
    assert GbAnswer.objects.filter(participant__event=ev).count() == 1
    p = GbParticipant.objects.get(event=ev, user=u)
    assert p.final_score == 1 and p.final_rank == 1


# ------------------------------------------------------------------ L2: join vs end + NULL rank


@pytest.mark.django_db(transaction=True)
def test_l2_join_end_race_and_results_null_rank_ordering_and_cursor() -> None:
    ev = services.create_demo_event(questions_count=1, title="l2-race")
    services.start_event(ev.id)
    early = _make_user("l2early")
    services.join_event(event_id=ev.id, principal=early)
    late = _make_user("l2late")

    # Concurrent end + join across two threads: late either gets 409 with no orphan row
    # or gets finalized cleanly with a non-null final_rank.
    barrier = threading.Barrier(2)
    join_outcome: list[str] = []

    def _join_worker() -> None:
        try:
            barrier.wait()
            services.join_event(event_id=ev.id, principal=late)
            join_outcome.append("ok")
        except ApiError:
            join_outcome.append("conflict")
        finally:
            connection.close()

    def _end_worker() -> None:
        try:
            barrier.wait()
            services.end_event(ev.id)
        finally:
            connection.close()

    t1 = threading.Thread(target=_join_worker)
    t2 = threading.Thread(target=_end_worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    ev.refresh_from_db()
    assert ev.status == GbEventStatus.ENDED and ev.finalized_at is not None
    for row in GbParticipant.objects.filter(event=ev):
        assert row.final_rank is not None

    # Defensive test: even if NULL final_rank rows exist, they sort LAST (never rank 1)
    # and cursor pagination with limit=1 visits every single row cleanly.
    ev2 = services.create_demo_event(questions_count=1, title="l2-null")
    services.start_event(ev2.id)
    u_rank1 = _make_user("l2r1")
    services.join_event(event_id=ev2.id, principal=u_rank1)
    services.end_event(ev2.id)

    u_null1 = _make_user("l2n1")
    u_null2 = _make_user("l2n2")
    GbParticipant.objects.create(event=ev2, user=u_null1, final_rank=None, final_score=0)
    GbParticipant.objects.create(event=ev2, user=u_null2, final_rank=None, final_score=0)

    res, _ = services.get_event_results(event_id=ev2.id, principal=u_null1)
    assert [(r["nickname"], r["rank"]) for r in res["rankings"]] == [
        ("l2r1", 1),
        ("l2n1", 2),
        ("l2n2", 2),
    ]
    assert res["me"] is not None and res["me"]["rank"] == 2

    seen: list[str] = []
    cursor: str | None = None
    for _ in range(6):
        page, cursor = services.get_event_results(
            event_id=ev2.id, principal=None, cursor=cursor, raw_limit="1"
        )
        seen.extend(r["nickname"] for r in page["rankings"])
        if cursor is None:
            break
    assert seen == ["l2r1", "l2n1", "l2n2"]
    assert cursor is None


# ------------------------------------------------------------------ L3: connect exception cleanup


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_l3_connect_unexpected_exception_and_group_add_failure_no_leaks() -> None:
    try:
        ev = await sync_to_async(services.create_demo_event)(questions_count=1, title="l3-leak")
        await sync_to_async(services.start_event)(ev.id)
        u = await sync_to_async(_make_user)("l3u1")

        # 1. sync_connection raises non-Redis unexpected ValueError -> 1011, 0 leaks
        async def boom_sync(_consumer: Any) -> None:
            raise ValueError("unexpected")

        j1, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
        with mock.patch.object(hub_mod.hub, "sync_connection", boom_sync):
            c1 = WebsocketCommunicator(application, j1["ws_path"], headers=_ws_headers())
            await c1.connect()
            frames = await _drain(c1)
            assert "close:1011" in _frame_types(frames)
            await c1.disconnect()

        await asyncio.sleep(0.05)
        assert dict(hub._ip_counts) == {}
        assert dict(hub._events) == {}
        assert dict(hub._tick_tasks) == {}

        # 2. channel_layer.group_add fails -> 1011, 0 leaks
        async def boom_group_add(*_a: Any, **_kw: Any) -> None:
            raise RuntimeError("channel layer down")

        from channels.layers import get_channel_layer

        j2, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
        layer = get_channel_layer()
        with mock.patch.object(layer, "group_add", boom_group_add):
            c2 = WebsocketCommunicator(application, j2["ws_path"], headers=_ws_headers())
            await c2.connect()
            frames2 = await _drain(c2)
            assert "close:1011" in _frame_types(frames2)
            await c2.disconnect()

        await asyncio.sleep(0.05)
        assert dict(hub._ip_counts) == {}
        assert dict(hub._events) == {}
        assert dict(hub._tick_tasks) == {}
    finally:
        await close_async_redis()


# ------------------------------------------------------------------ L5: user hard delete + CHECK


@pytest.mark.django_db(transaction=True)
def test_l5_user_hard_delete_sets_null_and_rejects_both_user_and_guest() -> None:
    ev = services.create_demo_event(questions_count=1, title="l5-del")
    services.start_event(ev.id)
    u = _make_user("l5del")
    services.join_event(event_id=ev.id, principal=u)

    # Hard delete works with SET_NULL and displays withdrawn researcher label
    u.delete()
    p = GbParticipant.objects.get(event=ev)
    assert p.user_id is None and p.guest_id is None
    assert p.display_nickname == "탈퇴한 연구원"

    # Both user AND guest_id on the same row is still blocked by CHECK constraint
    u2 = _make_user("l5both")
    with pytest.raises(IntegrityError):
        GbParticipant.objects.create(event=ev, user=u2, guest_id=uuid.uuid4())


# ------------------------------------------------------------------ L6: Subquery counts


@pytest.mark.django_db(transaction=True)
def test_l6_event_annotation_uses_subqueries_not_cartesian_join() -> None:
    ev = services.create_demo_event(questions_count=5, title="l6-subq")
    GbParticipant.objects.bulk_create(
        [GbParticipant(event=ev, guest_id=uuid.uuid4(), guest_nickname=f"g{i}") for i in range(12)]
    )
    qs = services._annotated_events().filter(pk=ev.id)
    sql = str(qs.query).upper()
    assert "COUNT(DISTINCT" not in sql
    assert "LEFT OUTER JOIN" not in sql
    annotated = qs.first()
    assert annotated is not None
    assert annotated.question_count == 5
    assert annotated.participant_count == 12


# ------------------------------------------------------------------ L9: finalize_failures cap


@pytest.mark.django_db(transaction=True)
@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
def test_l9_finalize_failure_cap_excludes_from_beat_and_cli_resets(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    ev = services.create_demo_event(questions_count=1, title="l9-cap")
    services.start_event(ev.id)
    gb.run_end_lua(get_redis(), ev.id)
    GbEvent.objects.filter(pk=ev.id).update(
        status=GbEventStatus.ENDED,
        updated_at=utc_now() - timedelta(minutes=2),
    )

    def _perm_fail(_eid: int, **_kw: Any) -> Any:
        raise ValueError("corrupted data")

    monkeypatch.setattr("apps.goldenbell.services.finalize_event", _perm_fail)

    with caplog.at_level(logging.ERROR, logger="apps.goldenbell.services"):
        for expected_failures in range(1, 5):
            with pytest.raises(ValueError, match="corrupted data"):
                finalize_event_task.apply(kwargs={"event_id": ev.id}, throw=True)
            ev.refresh_from_db()
            assert ev.settings["finalize_failures"] == expected_failures

    # Crossing > 3 logged ERROR once in services
    cap_logs = [r for r in caplog.records if "excluded from beat refinalize" in r.getMessage()]
    assert len(cap_logs) == 1

    # Beat now skips this event (> 3 failures)
    GbEvent.objects.filter(pk=ev.id).update(updated_at=utc_now() - timedelta(minutes=2))
    assert services.refinalize_stale_events(stale_after_sec=60) == 0

    # Manual CLI `gb_finalize` resets counter and completes finalization
    monkeypatch.undo()
    out = StringIO()
    call_command("gb_finalize", str(ev.id), stdout=out)
    ev.refresh_from_db()
    assert ev.finalized_at is not None
    assert ev.settings.get("finalize_failures", 0) == 0


# ------------------------------------------------------------------ N1: Script cache per client


@pytest.mark.asyncio
async def test_n1_scripts_cached_per_client() -> None:
    sync_client = get_redis()
    assert gb.GbScripts.register(sync_client) is gb.GbScripts.register(sync_client)
    try:
        async_client = get_async_redis()
        assert gb.GbScripts.register(async_client) is gb.GbScripts.register(async_client)
    finally:
        await close_async_redis()


# ------------------------------------------------------------------ L10: Concurrency + scope + TTL


@pytest.mark.django_db(transaction=True)
def test_l10_concurrent_join_same_user_and_during_next_role_consistency() -> None:
    ev = services.create_demo_event(questions_count=2, title="l10-joinrace")
    services.start_event(ev.id)
    u = _make_user("l10jr0")
    errors: list[str] = []
    ids: list[int] = []
    barrier = threading.Barrier(8)

    def _same_user() -> None:
        try:
            barrier.wait()
            payload, _ = services.join_event(event_id=ev.id, principal=u)
            ids.append(payload["participant"]["id"])
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))
        finally:
            connection.close()

    threads = [threading.Thread(target=_same_user) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(Counter(ids)) == 1
    assert GbParticipant.objects.filter(event=ev, user=u).count() == 1

    # 20 users joining concurrently with next_question: returned alive MUST match Redis alive set
    users = [_make_user(f"l10jn{i}") for i in range(20)]
    results: list[tuple[int, bool]] = []
    errs2: list[str] = []
    barrier2 = threading.Barrier(21)

    def _joiner(usr: User) -> None:
        try:
            barrier2.wait()
            payload, _ = services.join_event(event_id=ev.id, principal=usr)
            results.append((payload["participant"]["id"], payload["participant"]["alive"]))
        except Exception as exc:  # noqa: BLE001
            errs2.append(repr(exc))
        finally:
            connection.close()

    def _nexter() -> None:
        try:
            barrier2.wait()
            services.next_question(ev.id)
        finally:
            connection.close()

    threads2 = [threading.Thread(target=_joiner, args=(usr,)) for usr in users] + [
        threading.Thread(target=_nexter)
    ]
    for t in threads2:
        t.start()
    for t in threads2:
        t.join()

    assert errs2 == []
    alive_set = get_redis().smembers(gb.GbKeys(ev.id).alive)
    assert all((str(pid) in alive_set) == alive_flag for pid, alive_flag in results)


@pytest.mark.django_db(transaction=True)
def test_l10_guest_token_scope_and_full_ttl_coverage() -> None:
    ev = services.create_demo_event(questions_count=2, title="l10-scope")
    services.start_event(ev.id)
    api = APIClient()
    r = api.post("/api/v1/auth/guest", {"nickname": "게스트스코프"}, format="json")
    assert r.status_code == 201
    tok = r.json()["data"]["guest_token"]
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {tok}")

    assert api.get("/api/v1/admin/golden-bell/events").status_code == 401
    assert api.get(f"/api/v1/admin/golden-bell/events/{ev.id}").status_code == 401
    assert (
        api.post(
            f"/api/v1/golden-bell/events/{ev.id}/join", {"mode": "host"}, format="json"
        ).status_code
        == 403
    )
    assert api.get("/api/v1/me").status_code == 401

    rj = api.post(f"/api/v1/golden-bell/events/{ev.id}/join", {}, format="json")
    assert rj.status_code == 200
    pid = rj.json()["data"]["participant"]["id"]

    services.next_question(ev.id)
    _submit_lua_answer(ev.id, pid, 1, ev.questions.get(seq=1).answer)
    _force_close(ev.id)
    services.reveal_question(ev.id)
    services.end_event(ev.id)

    client = get_redis()
    keys = list(client.scan_iter(match=f"{settings.REDIS_KEY_PREFIX}gb:{ev.id}:*"))
    assert len(keys) > 0
    no_ttl = [k for k in keys if client.ttl(k) == -1]
    assert no_ttl == []


# ------------------------------------------------------------------ L10: WS protocol probes


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_l10_ws_malformed_oversized_rate_limit_and_edge_answers() -> None:
    try:
        ev = await sync_to_async(services.create_demo_event)(questions_count=1, title="l10-mal")
        await sync_to_async(services.start_event)(ev.id)
        u = await sync_to_async(_make_user)("l10mal")

        cases: list[tuple[str, str, Any, str]] = [
            ("oversized", "text", json.dumps({"type": "ping", "pad": "x" * 1100}), "close:1009"),
            ("binary", "bytes", b"\x00\x01", "close:4400"),
            ("not_json", "text", "{oops", "close:4400"),
            ("array", "text", "[1,2]", "close:4400"),
            ("unknown_type", "text", json.dumps({"type": "hello"}), "close:4400"),
            (
                "bool_seq",
                "text",
                json.dumps(
                    {"type": "answer", "seq": True, "answer": 0, "answer_id": str(uuid.uuid4())}
                ),
                "close:4400",
            ),
            (
                "bad_uuid",
                "text",
                json.dumps({"type": "answer", "seq": 1, "answer": 0, "answer_id": "x" * 32}),
                "close:4400",
            ),
            (
                "float_answer",
                "text",
                json.dumps(
                    {"type": "answer", "seq": 1, "answer": 0.5, "answer_id": str(uuid.uuid4())}
                ),
                "close:4400",
            ),
        ]
        for _name, kind, payload, expected_close in cases:
            j, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
            comm = WebsocketCommunicator(application, j["ws_path"], headers=_ws_headers())
            assert (await comm.connect())[0]
            await _drain(comm)
            if kind == "bytes":
                await comm.send_to(bytes_data=payload)
            else:
                await comm.send_to(text_data=payload)
            assert expected_close in _frame_types(await _drain(comm))
            await comm.disconnect()

        # Rate burst (>10 pings -> 4429)
        j_rate, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
        c_rate = WebsocketCommunicator(application, j_rate["ws_path"], headers=_ws_headers())
        assert (await c_rate.connect())[0]
        await _drain(c_rate)
        for _ in range(12):
            await c_rate.send_json_to({"type": "ping"})
        types = _frame_types(await _drain(c_rate, timeout=0.4))
        assert types.count("pong") == 10
        assert "close:4429" in types
        await c_rate.disconnect()

        # Huge seq / negative answer / huge answer rejected without creating stray keys
        j_edge, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
        c_edge = WebsocketCommunicator(application, j_edge["ws_path"], headers=_ws_headers())
        assert (await c_edge.connect())[0]
        await _drain(c_edge)
        await sync_to_async(services.next_question)(ev.id)
        await _drain(c_edge)

        for payload, expected_reason in (
            ({"seq": 10**30, "answer": 0}, "stale_seq"),
            ({"seq": 1, "answer": -1}, "invalid_answer"),
            ({"seq": 1, "answer": 10**30}, "invalid_answer"),
        ):
            await c_edge.send_json_to({"type": "answer", "answer_id": str(uuid.uuid4()), **payload})
            frames = await _drain(c_edge)
            reasons = [
                json.loads(f["text"]).get("reason") for f in frames if f["type"] == "websocket.send"
            ]
            assert reasons == [expected_reason]
        await c_edge.disconnect()

        stray = list(get_redis().scan_iter(match=f"{settings.REDIS_KEY_PREFIX}gb:{ev.id}:*10000*"))
        assert stray == []
    finally:
        await close_async_redis()


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_l10_ws_ip_limit_expired_ticket_idle_4408_and_cleanup() -> None:
    try:
        ev = await sync_to_async(services.create_demo_event)(questions_count=1, title="l10-ip")
        await sync_to_async(services.start_event)(ev.id)
        u = await sync_to_async(_make_user)("l10ip")

        # Per-IP limit 4429 + release on disconnect
        with override_settings(RT_MAX_CONNECTIONS_PER_IP=1):
            j1, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
            c1 = WebsocketCommunicator(application, j1["ws_path"], headers=_ws_headers())
            assert (await c1.connect())[0]
            await _drain(c1)

            j2, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
            c2 = WebsocketCommunicator(application, j2["ws_path"], headers=_ws_headers())
            assert (await c2.connect())[0]
            assert _frame_types(await _drain(c2)) == ["close:4429"]
            await c2.disconnect()

            await c1.disconnect()
            await asyncio.sleep(0.05)
            assert dict(hub._ip_counts) == {}
            assert dict(hub._events) == {}
            assert dict(hub._tick_tasks) == {}

            j3, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
            c3 = WebsocketCommunicator(application, j3["ws_path"], headers=_ws_headers())
            assert (await c3.connect())[0]
            assert _frame_types(await _drain(c3)) == ["state"]
            await c3.disconnect()

        # Expired ticket -> 4401
        j_exp, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
        get_redis().pexpire(gb.ticket_key(j_exp["ticket"]), 1)
        await asyncio.sleep(0.05)
        c_exp = WebsocketCommunicator(application, j_exp["ws_path"], headers=_ws_headers())
        assert (await c_exp.connect())[0]
        assert _frame_types(await _drain(c_exp)) == ["close:4401"]
        await c_exp.disconnect()

        # Idle timeout -> 4408
        with mock.patch.object(consumers_mod, "IDLE_TIMEOUT_SEC", 0.05):
            j_idle, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
            c_idle = WebsocketCommunicator(application, j_idle["ws_path"], headers=_ws_headers())
            assert (await c_idle.connect())[0]
            frames = await _drain(c_idle, timeout=0.3)
            assert "close:4408" in _frame_types(frames)
            await c_idle.disconnect()

        # Ended -> server closes 1000 -> full cleanup
        j_end, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
        c_end = WebsocketCommunicator(application, j_end["ws_path"], headers=_ws_headers())
        assert (await c_end.connect())[0]
        await _drain(c_end)
        await sync_to_async(services.end_event)(ev.id)
        assert _frame_types(await _drain(c_end)) == ["ended", "close:1000"]
        await c_end.disconnect()
        await asyncio.sleep(0.05)
        assert dict(hub._ip_counts) == {}
        assert dict(hub._events) == {}
        assert dict(hub._tick_tasks) == {}
    finally:
        await close_async_redis()


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_l10_ws_lost_signal_self_heal_spectator_eliminated_and_dead_server_stats() -> None:
    try:
        ev = await sync_to_async(services.create_demo_event)(questions_count=2, title="l10-heal")
        await sync_to_async(services.start_event)(ev.id)
        p1 = await sync_to_async(_make_user)("l10h1")
        p2 = await sync_to_async(_make_user)("l10h2")
        j1, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=p1)
        j2, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=p2)
        c1 = WebsocketCommunicator(application, j1["ws_path"], headers=_ws_headers())
        c2 = WebsocketCommunicator(application, j2["ws_path"], headers=_ws_headers())
        assert (await c1.connect())[0] and (await c2.connect())[0]
        await _drain(c1)
        await _drain(c2)

        # Suppress broadcast signal -> 1s tick_event self-heals and delivers `question`
        with mock.patch.object(services, "_broadcast_signal", lambda *_a, **_kw: None):
            await sync_to_async(services.next_question)(ev.id)
        assert _frame_types(await _drain(c1, timeout=0.15)) == []
        await hub.tick_event(ev.id)
        assert _frame_types(await _drain(c1, timeout=0.2)) == ["question"]
        assert _frame_types(await _drain(c2, timeout=0.2)) == ["question"]

        # Spectator joins mid-question -> state + question + board, answer rejected eliminated
        spec = await sync_to_async(_make_user)("l10spec")
        js, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=spec)
        assert js["participant"]["alive"] is False
        cs = WebsocketCommunicator(application, js["ws_path"], headers=_ws_headers())
        assert (await cs.connect())[0]
        assert _frame_types(await _drain(cs)) == ["state", "question", "board"]
        await cs.send_json_to(
            {"type": "answer", "seq": 1, "answer": 0, "answer_id": str(uuid.uuid4())}
        )
        spec_rej = json.loads((await _drain(cs))[0]["text"])
        assert spec_rej["type"] == "rejected" and spec_rej["reason"] == "eliminated"

        # p1 answers right, p2 answers wrong -> reveal eliminates p2 -> Q2 p2 answer rejected
        q1_ans = await sync_to_async(lambda: ev.questions.get(seq=1).answer)()
        await c1.send_json_to(
            {"type": "answer", "seq": 1, "answer": q1_ans, "answer_id": str(uuid.uuid4())}
        )
        await c2.send_json_to(
            {
                "type": "answer",
                "seq": 1,
                "answer": (q1_ans + 1) % 2,
                "answer_id": str(uuid.uuid4()),
            }
        )
        await _drain(c1)
        await _drain(c2)
        _force_close(ev.id)
        await sync_to_async(services.reveal_question)(ev.id)
        assert _frame_types(await _drain(c2)) == ["reveal", "eliminated", "board"]
        await _drain(c1)
        await _drain(cs)

        await sync_to_async(services.next_question)(ev.id)
        await _drain(c1)
        await _drain(c2)
        await _drain(cs)
        await c2.send_json_to(
            {"type": "answer", "seq": 2, "answer": 0, "answer_id": str(uuid.uuid4())}
        )
        elim_rej = json.loads((await _drain(c2))[0]["text"])
        assert elim_rej["type"] == "rejected" and elim_rej["reason"] == "eliminated"

        # End event (seq=2) + connect after ended -> ['state', 'board', 'ended', 'close:1000'] (R3)
        await sync_to_async(services.end_event)(ev.id)
        for comm in (c1, c2, cs):
            await _drain(comm)
            await comm.disconnect()

        tk = secrets.token_urlsafe(16)
        get_redis().set(
            gb.ticket_key(tk),
            gb.GbTicket(event_id=ev.id, participant_id=None, role=gb.Role.HOST).encode(),
            ex=30,
        )
        ce = WebsocketCommunicator(
            application, f"/ws/golden-bell/{ev.id}/?ticket={tk}", headers=_ws_headers()
        )
        assert (await ce.connect())[0]
        assert _frame_types(await _drain(ce)) == ["state", "board", "ended", "close:1000"]
        await ce.disconnect()

        # Two servers aggregate in host_stats; dead server drops after INSTANCE_WINDOW_MS
        with (
            mock.patch.object(gb, "INSTANCE_WINDOW_MS", 400),
            mock.patch.object(gb, "STATS_TTL_MS", 400),
        ):
            hub_a, hub_b = GoldenBellHub("srvA"), GoldenBellHub("srvB")

            class _FakeConn:
                def __init__(self, host: bool = False) -> None:
                    self.is_host = host
                    self.closed = False
                    self.seen = None

            eid = 987654
            await hub_a.tick_event(eid, [_FakeConn(), _FakeConn(), _FakeConn(True)])
            rb = await hub_b.tick_event(eid, [_FakeConn()] * 5)
            assert rb["servers"] == 2 and rb["totals"]["online"] == 7

            await asyncio.sleep(0.55)
            ra2 = await hub_a.tick_event(eid, [_FakeConn(), _FakeConn()])
            assert ra2["servers"] == 1 and ra2["totals"]["online"] == 2
    finally:
        await close_async_redis()

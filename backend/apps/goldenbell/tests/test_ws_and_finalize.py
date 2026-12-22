from __future__ import annotations

import json
import uuid
from datetime import timedelta
from io import StringIO
from typing import Any

import pytest
import redis
from asgiref.sync import sync_to_async
from celery.exceptions import Retry
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from apps.accounts.models import User, UserRole
from apps.common.redis import close_async_redis, get_redis, rkey
from apps.common.time import utc_now
from apps.goldenbell import redis_lua as gb
from apps.goldenbell import services
from apps.goldenbell.hub import hub
from apps.goldenbell.models import GbAnswer, GbEvent, GbEventStatus, GbParticipant
from apps.goldenbell.tasks import finalize_event_task, refinalize_stale_task
from config.asgi import application
from config.settings.base import _parse_int_range

VALID_PW = "CampusPass123"


def _ws_headers() -> list[tuple[bytes, bytes]]:
    return [(b"origin", settings.DOMAIN.encode("ascii"))]


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_ws_ticket_admission_errors_and_one_time_use() -> None:
    try:
        ev = await sync_to_async(services.create_demo_event)(questions_count=2, title="티켓 테스트")
        await sync_to_async(services.start_event)(ev.id)
        user = await sync_to_async(User.objects.create_user)(
            email="wst@example.com",
            password=VALID_PW,
            nickname="wstuser",
        )
        joined, _ = await sync_to_async(services.join_event)(
            event_id=ev.id,
            principal=user,
            mode=gb.Role.PLAYER,
        )
        ws_path = joined["ws_path"]
        ticket = joined["ticket"]

        # Wrong event_id in URL -> 4403 (consumes ticket)
        wrong_ev = WebsocketCommunicator(
            application,
            f"/ws/golden-bell/{ev.id + 999}/?ticket={ticket}",
            headers=_ws_headers(),
        )
        connected, _ = await wrong_ev.connect()
        assert connected is True
        close_frame = await wrong_ev.receive_output()
        assert close_frame["type"] == "websocket.close" and close_frame["code"] == 4403
        await wrong_ev.disconnect()

        # Reusing consumed ticket -> 4401
        reused = WebsocketCommunicator(application, ws_path, headers=_ws_headers())
        connected2, _ = await reused.connect()
        assert connected2 is True
        close_frame2 = await reused.receive_output()
        assert close_frame2["type"] == "websocket.close" and close_frame2["code"] == 4401
        await reused.disconnect()

        # Missing ticket -> 4401
        missing = WebsocketCommunicator(
            application,
            f"/ws/golden-bell/{ev.id}/",
            headers=_ws_headers(),
        )
        await missing.connect()
        close_frame3 = await missing.receive_output()
        assert close_frame3["type"] == "websocket.close" and close_frame3["code"] == 4401
        await missing.disconnect()

        # Disallowed Origin -> rejected at ASGI OriginValidator
        bad_origin = WebsocketCommunicator(
            application,
            ws_path,
            headers=[(b"origin", b"https://evil.example")],
        )
        connected_bad, _ = await bad_origin.connect()
        assert connected_bad is False
        await bad_origin.disconnect()
    finally:
        await close_async_redis()


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_ws_full_lifecycle_two_consumers_host_stats_and_reconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The test calls `hub.tick_event` itself. On a slow machine the background 1s tick would push
    # an extra `host_stats` in between and break the message order checked below.
    monkeypatch.setattr("apps.goldenbell.hub.TICK_INTERVAL_SEC", 3600.0)
    try:
        ev = await sync_to_async(services.create_demo_event)(
            questions_count=2,
            time_limit_sec=10,
            title="WS 풀 사이클",
        )
        await sync_to_async(services.start_event)(ev.id)

        admin = await sync_to_async(User.objects.create_user)(
            email="wshost@example.com",
            password=VALID_PW,
            nickname="wshost",
            role=UserRole.ADMIN,
        )
        u1 = await sync_to_async(User.objects.create_user)(
            email="wsp1@example.com", password=VALID_PW, nickname="wsp1"
        )
        u2 = await sync_to_async(User.objects.create_user)(
            email="wsp2@example.com", password=VALID_PW, nickname="wsp2"
        )

        j_host, _ = await sync_to_async(services.join_event)(
            event_id=ev.id, principal=admin, mode=gb.Role.HOST
        )
        j1, _ = await sync_to_async(services.join_event)(
            event_id=ev.id, principal=u1, mode=gb.Role.PLAYER
        )
        j2, _ = await sync_to_async(services.join_event)(
            event_id=ev.id, principal=u2, mode=gb.Role.PLAYER
        )

        c_host = WebsocketCommunicator(application, j_host["ws_path"], headers=_ws_headers())
        c1 = WebsocketCommunicator(application, j1["ws_path"], headers=_ws_headers())
        c2 = WebsocketCommunicator(application, j2["ws_path"], headers=_ws_headers())

        for comm in (c_host, c1, c2):
            ok, _ = await comm.connect()
            assert ok is True
            st = await comm.receive_json_from()
            assert st["type"] == "state" and st["phase"] == "waiting"

        # Ping -> pong
        await c1.send_json_to({"type": "ping"})
        pong = await c1.receive_json_from()
        assert pong["type"] == "pong" and isinstance(pong["server_ts"], int)

        # Host submitting answer -> rejected not_player (connection stays alive)
        aid_host = str(uuid.uuid4())
        await c_host.send_json_to({"type": "answer", "seq": 1, "answer": 0, "answer_id": aid_host})
        rej_host = await c_host.receive_json_from()
        assert rej_host == {
            "type": "rejected",
            "answer_id": aid_host,
            "seq": 1,
            "reason": "not_player",
        }

        # Trigger next question -> ALL subscribed consumers receive `question` via group `gb.{id}`
        q1_answer = await sync_to_async(lambda: ev.questions.get(seq=1).answer)()
        await sync_to_async(services.next_question)(ev.id)
        for comm in (c_host, c1, c2):
            qmsg = await comm.receive_json_from()
            assert qmsg["type"] == "question" and qmsg["seq"] == 1

        # Player 1 answers correctly, Player 2 answers wrongly
        aid1 = str(uuid.uuid4())
        aid2 = str(uuid.uuid4())
        wrong_ans = 1 if q1_answer == 0 else 0
        await c1.send_json_to({"type": "answer", "seq": 1, "answer": q1_answer, "answer_id": aid1})
        await c2.send_json_to({"type": "answer", "seq": 1, "answer": wrong_ans, "answer_id": aid2})
        ack1 = await c1.receive_json_from()
        ack2 = await c2.receive_json_from()
        assert ack1 == {"type": "ack", "answer_id": aid1, "seq": 1}
        assert ack2 == {"type": "ack", "answer_id": aid2, "seq": 1}

        # Trigger 1s stats tick -> host receives host_stats + board
        await hub.tick_event(ev.id)
        hs = await c_host.receive_json_from()
        assert hs["type"] == "host_stats"
        assert hs["online"] == 2 and hs["answered"] == 2 and hs["servers"] == 1
        assert "lost" not in hs  # D51
        hb = await c_host.receive_json_from()
        assert hb["type"] == "board"

        # Reveal after deadline+grace -> c1: reveal+board; c2: reveal+eliminated+board
        now = gb.redis_time_ms(get_redis())
        get_redis().hset(gb.GbKeys(ev.id).state, "deadline_ts", str(now - 600))
        await sync_to_async(services.reveal_question)(ev.id)

        rev1 = await c1.receive_json_from()
        brd1 = await c1.receive_json_from()
        assert rev1["type"] == "reveal" and rev1["correct"] == 1 and rev1["eliminated"] == 1
        assert brd1["type"] == "board" and brd1["me"]["rank"] == 1 and brd1["me"]["score"] == 1

        rev2 = await c2.receive_json_from()
        elim2 = await c2.receive_json_from()
        brd2 = await c2.receive_json_from()
        assert rev2["type"] == "reveal"
        assert elim2 == {"type": "eliminated", "seq": 1}
        assert brd2["type"] == "board" and brd2["me"]["score"] == 0

        # Drain host's reveal + board
        assert (await c_host.receive_json_from())["type"] == "reveal"
        assert (await c_host.receive_json_from())["type"] == "board"

        # Reconnect flow: c1 disconnects, re-joins for a new ticket, reconnects -> state resync
        await c1.disconnect()
        j1_re, _ = await sync_to_async(services.join_event)(
            event_id=ev.id, principal=u1, mode=gb.Role.PLAYER
        )
        c1_re = WebsocketCommunicator(application, j1_re["ws_path"], headers=_ws_headers())
        assert (await c1_re.connect())[0] is True
        st_re = await c1_re.receive_json_from()
        assert st_re["type"] == "state" and st_re["phase"] == "reveal" and st_re["me"]["score"] == 1
        assert (await c1_re.receive_json_from())["type"] == "reveal"
        assert (await c1_re.receive_json_from())["type"] == "board"

        # End event -> everyone gets `ended` + close 1000
        await sync_to_async(services.end_event)(ev.id)
        for comm in (c_host, c1_re, c2):
            end_msg = await comm.receive_json_from()
            assert end_msg["type"] == "ended"
            close_ev = await comm.receive_output()
            assert close_ev["type"] == "websocket.close" and close_ev["code"] == 1000
            await comm.disconnect()
    finally:
        await close_async_redis()


@pytest.mark.django_db
def test_finalize_idempotent_competition_ranks_ttl_beat_and_cli(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ev = services.create_demo_event(questions_count=2, time_limit_sec=10, title="확정 테스트")
    services.start_event(ev.id)

    u1 = User.objects.create_user(email="f1@example.com", password=VALID_PW, nickname="fin1")
    u2 = User.objects.create_user(email="f2@example.com", password=VALID_PW, nickname="fin2")
    u3 = User.objects.create_user(email="f3@example.com", password=VALID_PW, nickname="fin3")
    u4 = User.objects.create_user(email="f4@example.com", password=VALID_PW, nickname="fin4")

    p1 = services.join_event(event_id=ev.id, principal=u1)[0]["participant"]["id"]
    p2 = services.join_event(event_id=ev.id, principal=u2)[0]["participant"]["id"]
    p3 = services.join_event(event_id=ev.id, principal=u3)[0]["participant"]["id"]

    # Advance to Q1 and join u4 as spectator (0 points)
    services.next_question(ev.id)
    p4 = services.join_event(event_id=ev.id, principal=u4)[0]["participant"]["id"]

    client = get_redis()
    k = gb.GbKeys(ev.id)
    scripts = gb.GbScripts.register(client)
    q1_ans = ev.questions.get(seq=1).answer
    wrong_ans = 1 if q1_ans == 0 else 0

    for pid, choice in ((p1, q1_ans), (p2, q1_ans), (p3, wrong_ans)):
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
            args=[str(pid), "1", str(choice), str(uuid.uuid4())],
        )

    now = gb.redis_time_ms(client)
    client.hset(k.state, "deadline_ts", str(now - 600))
    services.reveal_question(ev.id)
    # Make p1 and p2 tie exactly in board score to test competition ranks (1, 1, 3, 3)
    tied_z = gb.board_points(500)
    client.zadd(k.board, {str(p1): tied_z, str(p2): tied_z})

    # Simulate publish_on_commit failure during end_event -> Beat refinalize_stale rescues it!
    monkeypatch.setattr("apps.goldenbell.services.publish_on_commit", lambda *_a, **_kw: None)
    services.end_event(ev.id)
    ev.refresh_from_db()
    assert ev.status == GbEventStatus.ENDED
    assert ev.finalized_at is None

    # Recent (< 1 min) ended event is not yet stale; backdate updated_at -> Beat finalizes it.
    assert refinalize_stale_task.apply().get() == 0
    GbEvent.objects.filter(pk=ev.id).update(updated_at=utc_now() - timedelta(minutes=2))
    dispatched = refinalize_stale_task.apply().get()
    assert dispatched == 1

    ev.refresh_from_db()
    assert ev.finalized_at is not None
    assert GbAnswer.objects.filter(participant__event=ev).count() == 3

    by_id = {p.id: p for p in GbParticipant.objects.filter(event=ev)}
    assert by_id[p1].final_rank == 1 and by_id[p1].final_score == 1
    assert by_id[p2].final_rank == 1 and by_id[p2].final_score == 1
    assert by_id[p3].final_rank == 3 and by_id[p3].eliminated_at_seq == 1
    assert (
        by_id[p4].final_rank == 3
        and by_id[p4].final_score == 0
        and by_id[p4].eliminated_at_seq is None
    )

    # 1-day TTL set on Redis keys
    assert 0 < client.ttl(k.state) <= gb.EVENT_TTL_SEC

    # Second finalize + CLI `gb_finalize` are idempotent
    second = services.finalize_event(ev.id)
    assert second.found is True and second.recomputed is False
    assert GbAnswer.objects.filter(participant__event=ev).count() == 3

    out = StringIO()
    call_command("gb_finalize", str(ev.id), stdout=out)
    assert f"event={ev.id}" in out.getvalue()


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
def test_finalize_task_retries_transient_error_and_records_dlq(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _boom(_event_id: int) -> Any:
        raise redis.exceptions.ConnectionError("redis down")

    monkeypatch.setattr("apps.goldenbell.services.finalize_event", _boom)

    for retry_num, expected_cd in ((0, 2), (1, 4), (2, 8)):
        with pytest.raises(Retry) as exc_info:
            finalize_event_task.apply(kwargs={"event_id": 777}, retries=retry_num, throw=True)
        assert exc_info.value.when == expected_cd

    with pytest.raises(redis.exceptions.ConnectionError):
        finalize_event_task.apply(kwargs={"event_id": 777}, retries=3, throw=True)
    dlq = get_redis().lrange(rkey("dlq", "goldenbell.finalize_event"), 0, -1)
    assert len(dlq) == 1
    assert json.loads(dlq[0])["payload"]["event_id"] == 777


@pytest.mark.django_db
def test_gb_create_demo_command_debug_guard_and_snapshots() -> None:
    with override_settings(DEBUG=False):
        with pytest.raises(CommandError, match="DEBUG=1"):
            call_command("gb_create_demo")

        out = StringIO()
        call_command(
            "gb_create_demo",
            "--questions",
            "20",
            "--time-limit-sec",
            "12",
            "--force",
            stdout=out,
        )
        eid = int(out.getvalue().strip())
        ev = GbEvent.objects.get(pk=eid)
        assert ev.status == GbEventStatus.SCHEDULED
        assert ev.time_limit_sec == 12
        qs = list(ev.questions.order_by("seq"))
        assert len(qs) == 20
        for q in qs:
            assert 0 <= q.answer < len(q.choices)
            assert q.explanation


def test_gb_answer_grace_ms_range_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GB_ANSWER_GRACE_MS", "0")
    assert _parse_int_range("GB_ANSWER_GRACE_MS", "500", min_value=0, max_value=5000) == 0
    monkeypatch.setenv("GB_ANSWER_GRACE_MS", "5000")
    assert _parse_int_range("GB_ANSWER_GRACE_MS", "500", min_value=0, max_value=5000) == 5000

    for bad in ("-1", "5001", "notanint"):
        monkeypatch.setenv("GB_ANSWER_GRACE_MS", bad)
        with pytest.raises(ImproperlyConfigured):
            _parse_int_range("GB_ANSWER_GRACE_MS", "500", min_value=0, max_value=5000)

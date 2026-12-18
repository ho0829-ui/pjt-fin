"""Tests for F-GB follow-up fixes: R1 (FOR SHARE), R3 (ended board), R4 (repair), R5 (ENDED)."""

from __future__ import annotations

import json
import secrets
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from unittest import mock

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext

from apps.accounts.models import User
from apps.common.exceptions import ApiError, ErrorCode
from apps.common.redis import close_async_redis, close_redis, delete_by_prefix, get_redis
from apps.common.time import utc_now
from apps.common.ws.runtime import ws_runtime
from apps.goldenbell import redis_lua as gb
from apps.goldenbell import services
from apps.goldenbell.consumers import GoldenBellConsumer
from apps.goldenbell.hub import hub
from apps.goldenbell.models import GbEvent, GbEventStatus
from config.asgi import application

PW = "Passw0rd" + secrets.token_hex(4)


@pytest.fixture(autouse=True)
def _clean_followup_env() -> Iterator[None]:
    prefix = settings.REDIS_KEY_PREFIX
    assert prefix.startswith("test:")
    delete_by_prefix(prefix)
    ws_runtime.reset_for_tests()
    yield
    ws_runtime.reset_for_tests()
    delete_by_prefix(prefix)
    close_redis()


def _make_user(tag: str) -> User:
    return User.objects.create_user(
        email=f"{tag}-{secrets.token_hex(3)}@example.com",
        password=PW,
        nickname=f"{tag[:6]}{secrets.token_hex(2)}",
    )


def _ws_headers() -> list[tuple[bytes, bytes]]:
    return [(b"origin", settings.DOMAIN.encode("ascii"))]


async def _drain(comm: WebsocketCommunicator, timeout: float = 0.25) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    while True:
        if await comm.receive_nothing(timeout=timeout):
            return frames
        frame = await comm.receive_output()
        frames.append(frame)
        if frame["type"] == "websocket.close":
            return frames


def _msg_types(frames: list[dict[str, Any]]) -> list[str]:
    return [json.loads(f["text"])["type"] for f in frames if f["type"] == "websocket.send"]


# --- R1: join_event uses FOR SHARE and does not serialize concurrent joins ------------------


@pytest.mark.django_db(transaction=True)
def test_r1_join_uses_for_share_and_concurrent_joins_do_not_block_each_other() -> None:
    ev = services.create_demo_event(questions_count=1, title="r1-share")
    services.start_event(ev.id)
    u1 = _make_user("r1u1")
    u2 = _make_user("r1u2")

    # 1. Verify SQL contains FOR SHARE and no FOR UPDATE
    with CaptureQueriesContext(connection) as ctx:
        services.join_event(event_id=ev.id, principal=u1)

    sqls = [q["sql"].upper() for q in ctx.captured_queries]
    assert any("FOR SHARE" in sql for sql in sqls), f"expected FOR SHARE in {sqls}"
    assert not any("FOR UPDATE" in sql for sql in sqls), f"unexpected FOR UPDATE in {sqls}"

    # 2. Holding FOR SHARE in tx1 must not block a concurrent join_event in tx2
    lock_held = threading.Event()
    release_lock = threading.Event()
    holder_err: list[BaseException] = []
    joiner_err: list[BaseException] = []
    joiner_elapsed: list[float] = []

    def _holder() -> None:
        try:
            with transaction.atomic():
                locked = services._lock_event_for_share(ev.id)
                assert locked is not None
                lock_held.set()
                release_lock.wait(timeout=5.0)
        except BaseException as exc:  # noqa: BLE001
            holder_err.append(exc)
        finally:
            connection.close()

    def _joiner() -> None:
        try:
            t0 = time.monotonic()
            payload, _ = services.join_event(event_id=ev.id, principal=u2)
            joiner_elapsed.append(time.monotonic() - t0)
            assert payload["participant"]["id"] is not None
        except BaseException as exc:  # noqa: BLE001
            joiner_err.append(exc)
        finally:
            connection.close()

    t_hold = threading.Thread(target=_holder)
    t_hold.start()
    assert lock_held.wait(timeout=3.0)

    t_join = threading.Thread(target=_joiner)
    t_join.start()
    t_join.join(timeout=2.0)
    joined_while_held = not t_join.is_alive()

    release_lock.set()
    t_hold.join(timeout=3.0)
    if not joined_while_held:
        t_join.join(timeout=3.0)

    assert not holder_err, holder_err
    assert not joiner_err, joiner_err
    assert joined_while_held, "join_event blocked waiting for another FOR SHARE lock"
    assert joiner_elapsed and joiner_elapsed[0] < 1.5


# --- R3: initial connect after ended sends board when seq >= 1, omits when seq == 0 ---------


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_r3_ended_initial_connect_sends_board_for_seq_ge_1_and_omits_for_seq_0() -> None:
    try:
        # Case 1: seq >= 1 -> late initial connect receives ['state', 'board', 'ended']
        ev1 = await sync_to_async(services.create_demo_event)(questions_count=1, title="r3-seq1")
        await sync_to_async(services.start_event)(ev1.id)
        u_stay = await sync_to_async(_make_user)("r3stay")
        u_late = await sync_to_async(_make_user)("r3late")

        j_stay, _ = await sync_to_async(services.join_event)(event_id=ev1.id, principal=u_stay)
        j_late, _ = await sync_to_async(services.join_event)(event_id=ev1.id, principal=u_late)

        c_stay = WebsocketCommunicator(application, j_stay["ws_path"], headers=_ws_headers())
        assert (await c_stay.connect())[0] is True
        await _drain(c_stay)

        await sync_to_async(services.next_question)(ev1.id)
        await _drain(c_stay)
        q1_ans = await sync_to_async(lambda: ev1.questions.get(seq=1).answer)()
        await c_stay.send_json_to(
            {"type": "answer", "seq": 1, "answer": q1_ans, "answer_id": str(uuid.uuid4())}
        )
        assert _msg_types(await _drain(c_stay)) == ["ack"]

        # End event while c_stay is already connected and j_late ticket is still unused
        await sync_to_async(services.end_event)(ev1.id)
        stay_frames = await _drain(c_stay, timeout=0.5)
        assert _msg_types(stay_frames) == ["ended"]
        assert [f["code"] for f in stay_frames if f["type"] == "websocket.close"] == [1000]
        await c_stay.disconnect()

        # First connect after end (seq == 1) -> state -> board -> ended -> close 1000
        c_late = WebsocketCommunicator(application, j_late["ws_path"], headers=_ws_headers())
        assert (await c_late.connect())[0] is True
        late_frames = await _drain(c_late, timeout=0.5)
        assert _msg_types(late_frames) == ["state", "board", "ended"]
        assert [f["code"] for f in late_frames if f["type"] == "websocket.close"] == [1000]
        board_msg = json.loads(late_frames[1]["text"])
        assert board_msg["participants"] == 2
        assert len(board_msg["top"]) == 2
        assert board_msg["me"]["score"] == 0
        await c_late.disconnect()

        # Case 2: seq == 0 (ended in waiting) -> late initial connect receives ['state', 'ended']
        ev0 = await sync_to_async(services.create_demo_event)(questions_count=1, title="r3-seq0")
        await sync_to_async(services.start_event)(ev0.id)
        u_stay0 = await sync_to_async(_make_user)("r3s0")
        u_late0 = await sync_to_async(_make_user)("r3l0")

        j_stay0, _ = await sync_to_async(services.join_event)(event_id=ev0.id, principal=u_stay0)
        j_late0, _ = await sync_to_async(services.join_event)(event_id=ev0.id, principal=u_late0)

        c_stay0 = WebsocketCommunicator(application, j_stay0["ws_path"], headers=_ws_headers())
        assert (await c_stay0.connect())[0] is True
        await _drain(c_stay0)

        await sync_to_async(services.end_event)(ev0.id)
        stay0_frames = await _drain(c_stay0, timeout=0.5)
        assert _msg_types(stay0_frames) == ["ended"]
        await c_stay0.disconnect()

        c_late0 = WebsocketCommunicator(application, j_late0["ws_path"], headers=_ws_headers())
        assert (await c_late0.connect())[0] is True
        late0_frames = await _drain(c_late0, timeout=0.5)
        assert _msg_types(late0_frames) == ["state", "ended"]
        assert [f["code"] for f in late0_frames if f["type"] == "websocket.close"] == [1000]
        await c_late0.disconnect()
    finally:
        await close_async_redis()


# --- R4: finalize_event(repair=True) rejects scheduled events cleanly -----------------------


@pytest.mark.django_db(transaction=True)
def test_r4_repair_rejects_scheduled_without_side_effects_and_allows_live_and_ended() -> None:
    ev_sched = services.create_demo_event(questions_count=1, title="r4-sched")
    r = get_redis()
    prefix = settings.REDIS_KEY_PREFIX

    # Service refuses scheduled with 409 not_started BEFORE END_LUA
    with mock.patch.object(gb, "run_end_lua", wraps=gb.run_end_lua) as spy_end:
        with pytest.raises(ApiError) as ei:
            services.finalize_event(ev_sched.id, repair=True)
        assert ei.value.status_code == 409
        assert ei.value.code == ErrorCode.INVALID_STATE
        assert ei.value.details.get("reason") == "not_started"
        spy_end.assert_not_called()

    ev_sched.refresh_from_db()
    assert ev_sched.status == GbEventStatus.SCHEDULED
    assert ev_sched.finalized_at is None
    assert list(r.scan_iter(match=f"{prefix}gb:{ev_sched.id}:*")) == []

    # CLI raises CommandError with human-readable explanation and leaves DB/Redis unchanged
    with pytest.raises(CommandError, match="not_started"):
        call_command("gb_finalize", str(ev_sched.id), "--repair")
    ev_sched.refresh_from_db()
    assert ev_sched.status == GbEventStatus.SCHEDULED
    assert ev_sched.finalized_at is None

    # live event with repair=True succeeds (forces ended + finalizes)
    ev_live = services.create_demo_event(questions_count=1, title="r4-live")
    services.start_event(ev_live.id)
    res_live = services.finalize_event(ev_live.id, repair=True)
    assert res_live.found is True and res_live.recomputed is True
    ev_live.refresh_from_db()
    assert ev_live.status == GbEventStatus.ENDED and ev_live.finalized_at is not None

    # ended event with repair=True also succeeds idempotently
    res_ended = services.finalize_event(ev_live.id, repair=True)
    assert res_ended.found is True and res_ended.recomputed is False


# --- R5: Beat recovery and end_event race broadcast ENDED; missing state safe in hub --------


@pytest.mark.django_db(transaction=True)
def test_r5_beat_recovery_and_end_race_broadcast_ended() -> None:
    r = get_redis()

    # 1. Beat live->ended with Redis state present (seq=2) -> broadcasts ENDED seq=2 once
    ev1 = services.create_demo_event(questions_count=2, title="r5-beat-state")
    services.start_event(ev1.id)
    services.next_question(ev1.id)
    k1 = gb.GbKeys(ev1.id)
    r.hset(k1.state, mapping={"phase": gb.Phase.ENDED, "seq": "2"})
    GbEvent.objects.filter(pk=ev1.id).update(updated_at=utc_now() - timedelta(minutes=2))

    with mock.patch.object(services, "_broadcast_signal") as spy_bc:
        enqueued = services.refinalize_stale_events(stale_after_sec=60)
    assert enqueued == 1
    spy_bc.assert_called_once_with(ev1.id, gb.BroadcastKind.ENDED, 2)

    # 2. Beat live->ended with Redis state missing -> broadcasts ENDED seq=0 once
    ev2 = services.create_demo_event(questions_count=1, title="r5-beat-missing")
    services.start_event(ev2.id)
    r.delete(gb.GbKeys(ev2.id).state)
    GbEvent.objects.filter(pk=ev2.id).update(updated_at=utc_now() - timedelta(minutes=2))

    with mock.patch.object(services, "_broadcast_signal") as spy_bc2:
        enqueued2 = services.refinalize_stale_events(stale_after_sec=60)
    assert enqueued2 == 1
    spy_bc2.assert_called_once_with(ev2.id, gb.BroadcastKind.ENDED, 0)

    # 3. Healthy live event (DB unchanged) -> 0 broadcasts
    ev3 = services.create_demo_event(questions_count=1, title="r5-healthy-live")
    services.start_event(ev3.id)
    GbEvent.objects.filter(pk=ev3.id).update(updated_at=utc_now() - timedelta(minutes=2))
    with mock.patch.object(services, "_broadcast_signal") as spy_bc3:
        enqueued3 = services.refinalize_stale_events(stale_after_sec=60)
    assert enqueued3 == 0
    spy_bc3.assert_not_called()

    # 4. end_event race: END_LUA returns ok (seq=1), then Beat updates DB to ended before DB lock
    services.next_question(ev3.id)
    real_run_end = gb.run_end_lua

    def _run_end_then_beat_updates_db(client: Any, eid: int) -> list[Any]:
        res = real_run_end(client, eid)
        GbEvent.objects.filter(pk=eid).update(status=GbEventStatus.ENDED, updated_at=utc_now())
        return res

    with (
        mock.patch.object(gb, "run_end_lua", side_effect=_run_end_then_beat_updates_db),
        mock.patch.object(services, "_broadcast_signal") as spy_bc4,
    ):
        with pytest.raises(ApiError) as ei:
            services.end_event(ev3.id)
        assert ei.value.status_code == 409
        assert ei.value.details.get("reason") == "not_live"
        spy_bc4.assert_called_once_with(ev3.id, gb.BroadcastKind.ENDED, 1)


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_r5_hub_handles_ended_signal_without_error_when_redis_state_missing() -> None:
    try:
        ev = await sync_to_async(services.create_demo_event)(questions_count=1, title="r5-hub-miss")
        await sync_to_async(services.start_event)(ev.id)

        consumer = GoldenBellConsumer()
        consumer.event_id = ev.id
        consumer.participant_id = None
        consumer.role = gb.Role.HOST
        consumer.closed = False

        # Delete Redis state key so async_read_state returns None
        get_redis().delete(gb.GbKeys(ev.id).state)

        # Receiving ENDED signal when Redis state is absent must not raise
        await consumer.gb_signal({"type": "gb.signal", "kind": gb.BroadcastKind.ENDED, "seq": 0})
        await hub.sync_connection(consumer)
    finally:
        await close_async_redis()

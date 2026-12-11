"""F-RT integration tests for goldenbell: shared IP cap (campus+gb) and SIGTERM draining 1012."""

from __future__ import annotations

import asyncio
import secrets
import time
from typing import Any
from unittest import mock

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.test import override_settings
from redis.exceptions import ConnectionError as RedisConnectionError

from apps.accounts.models import User
from apps.campus.presence import campus_presence
from apps.common.redis import close_async_redis, get_redis
from apps.common.ws.codes import CLOSE_SERVER_RESTART
from apps.common.ws.runtime import ws_runtime
from apps.goldenbell import consumers as gb_consumers
from apps.goldenbell import redis_lua as gb
from apps.goldenbell import services
from apps.goldenbell.hub import hub
from config.asgi import application

PW = "Passw0rd" + secrets.token_hex(4)


def _headers(xff: bytes | None = None) -> list[tuple[bytes, bytes]]:
    hdrs = [(b"origin", settings.DOMAIN.encode("ascii"))]
    if xff is not None:
        hdrs.append((b"x-forwarded-for", xff))
    return hdrs


async def _drain_frames(comm: WebsocketCommunicator, timeout: float = 0.25) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while True:
        if await comm.receive_nothing(timeout=timeout):
            return out
        f = await comm.receive_output()
        out.append(f)
        if f["type"] == "websocket.close":
            return out


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_shared_ip_limit_across_campus_and_goldenbell() -> None:
    ws_runtime.reset_for_tests()
    campus_presence.reset_for_tests()
    try:
        ev = await sync_to_async(services.create_demo_event)(questions_count=1, title="ip-shared")
        await sync_to_async(services.start_event)(ev.id)
        u = await sync_to_async(User.objects.create_user)(
            email="rtip@example.com", password=PW, nickname="rtipuser"
        )

        with override_settings(RT_MAX_CONNECTIONS_PER_IP=2):
            # 1 campus + 1 goldenbell = 2 (at cap)
            c_campus = WebsocketCommunicator(application, "/ws/campus/", headers=_headers())
            assert (await c_campus.connect())[0] is True
            await c_campus.receive_json_from()

            j1, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
            c_gb = WebsocketCommunicator(application, j1["ws_path"], headers=_headers())
            assert (await c_gb.connect())[0] is True
            await c_gb.receive_json_from()

            # 3rd connection (campus) -> 4429
            c_campus2 = WebsocketCommunicator(application, "/ws/campus/", headers=_headers())
            assert (await c_campus2.connect())[0] is True
            frames_c = await _drain_frames(c_campus2)
            assert [f["code"] for f in frames_c if f["type"] == "websocket.close"] == [4429]
            await c_campus2.disconnect()

            # 3rd connection (goldenbell) -> 4429
            j2, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
            c_gb2 = WebsocketCommunicator(application, j2["ws_path"], headers=_headers())
            assert (await c_gb2.connect())[0] is True
            frames_g = await _drain_frames(c_gb2)
            assert [f["code"] for f in frames_g if f["type"] == "websocket.close"] == [4429]
            await c_gb2.disconnect()

            # Closing campus frees 1 slot -> goldenbell succeeds
            await c_campus.disconnect()
            await asyncio.sleep(0.05)
            j3, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
            c_gb3 = WebsocketCommunicator(application, j3["ws_path"], headers=_headers())
            assert (await c_gb3.connect())[0] is True
            st = await c_gb3.receive_json_from()
            assert st["type"] == "state"

            await c_gb.disconnect()
            await c_gb3.disconnect()
            await asyncio.sleep(0.05)
            assert dict(ws_runtime._ip_counts) == {}
    finally:
        ws_runtime.reset_for_tests()
        campus_presence.reset_for_tests()
        await close_async_redis()


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_goldenbell_receives_1012_and_cleans_instance_stats_on_drain() -> None:
    ws_runtime.reset_for_tests()
    campus_presence.reset_for_tests()
    try:
        ev = await sync_to_async(services.create_demo_event)(questions_count=1, title="gb-drain")
        await sync_to_async(services.start_event)(ev.id)
        u = await sync_to_async(User.objects.create_user)(
            email="gbdr@example.com", password=PW, nickname="gbdruser"
        )
        j, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
        c_gb = WebsocketCommunicator(application, j["ws_path"], headers=_headers())
        assert (await c_gb.connect())[0] is True
        await c_gb.receive_json_from()

        # Publish goldenbell instance stats key so we can verify drain removes it
        await hub.tick_event(ev.id)
        r = get_redis()
        k = gb.GbKeys(ev.id)
        assert r.exists(k.stats(hub.instance_id)) == 1
        assert r.zscore(k.instances, hub.instance_id) is not None

        # Trigger drain -> consumer gets 1012 and instance keys are removed
        drain_task = asyncio.create_task(ws_runtime.drain(timeout_sec=0.4))
        frames = await _drain_frames(c_gb, timeout=0.5)
        assert [f["code"] for f in frames if f["type"] == "websocket.close"] == [
            CLOSE_SERVER_RESTART
        ]
        await c_gb.disconnect()
        remaining = await drain_task
        assert remaining == 0
        assert r.exists(k.stats(hub.instance_id)) == 0
        assert r.zscore(k.instances, hub.instance_id) is None
    finally:
        ws_runtime.reset_for_tests()
        campus_presence.reset_for_tests()
        await close_async_redis()


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_goldenbell_consumer_crash_cancel_and_channel_layer_error_cleanup() -> None:
    """M1: GoldenBellConsumer cleans up slots, hub, and group_discard without disconnect()."""
    ws_runtime.reset_for_tests()
    campus_presence.reset_for_tests()
    try:
        ev = await sync_to_async(services.create_demo_event)(questions_count=1, title="gb-crash")
        await sync_to_async(services.start_event)(ev.id)
        u = await sync_to_async(User.objects.create_user)(
            email="gbcrash@example.com", password=PW, nickname="gbcrashuser"
        )

        # 1. Crash on receive() exception and on task cancellation
        for mode in ("exception", "cancel"):
            j, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
            qs = j["ws_path"].split("?", 1)[1].encode("ascii")
            connected = asyncio.Event()
            trigger = asyncio.Event()

            async def _receive(
                *,
                _mode: str = mode,
                _connected: asyncio.Event = connected,
                _trigger: asyncio.Event = trigger,
            ) -> dict[str, Any]:
                if not _connected.is_set():
                    _connected.set()
                    return {"type": "websocket.connect"}
                await _trigger.wait()
                if _mode == "exception":
                    raise RuntimeError("simulated gb receive failure")
                await asyncio.sleep(60)
                return {"type": "websocket.disconnect", "code": 1006}

            async def _send(_msg: dict[str, Any]) -> None:
                return None

            scope: dict[str, Any] = {
                "type": "websocket",
                "path": f"/ws/golden-bell/{ev.id}/",
                "query_string": qs,
                "headers": _headers(),
                "client": ("127.0.0.1", 55002),
                "url_route": {"args": (), "kwargs": {"event_id": ev.id}},
            }
            app = gb_consumers.GoldenBellConsumer.as_asgi()
            task = asyncio.create_task(app(scope, _receive, _send))
            await asyncio.wait_for(connected.wait(), timeout=2.0)
            await asyncio.sleep(0.05)

            assert ws_runtime.active_count() == 1
            assert ws_runtime.ip_count("127.0.0.1") == 1
            assert len(hub._events.get(ev.id, set())) == 1

            if mode == "exception":
                trigger.set()
                with pytest.raises(RuntimeError, match="simulated gb receive failure"):
                    await task
            else:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task

            assert ws_runtime.active_count() == 0
            assert dict(ws_runtime._ip_counts) == {}
            assert len(hub._events.get(ev.id, set())) == 0

        # 2. Channel layer receive() raising ConnectionError -> group_discard + 0 leaks
        j_cl, _ = await sync_to_async(services.join_event)(event_id=ev.id, principal=u)
        qs_cl = j_cl["ws_path"].split("?", 1)[1].encode("ascii")
        fail_channel = asyncio.Event()
        joined_groups: list[tuple[str, str]] = []
        discarded_groups: list[tuple[str, str]] = []

        class _FailingChannelLayer:
            async def new_channel(self) -> str:
                return "specific.gbcrash!test"

            async def group_add(self, group: str, channel: str) -> None:
                joined_groups.append((group, channel))

            async def group_discard(self, group: str, channel: str) -> None:
                discarded_groups.append((group, channel))

            async def receive(self, _channel: str) -> dict[str, Any]:
                await fail_channel.wait()
                raise RedisConnectionError("redis channel layer connection reset")

        connected_cl = asyncio.Event()

        async def _recv_cl() -> dict[str, Any]:
            if not connected_cl.is_set():
                connected_cl.set()
                return {"type": "websocket.connect"}
            await asyncio.sleep(60)
            return {"type": "websocket.disconnect", "code": 1006}

        async def _send_cl(_msg: dict[str, Any]) -> None:
            return None

        scope_cl: dict[str, Any] = {
            "type": "websocket",
            "path": f"/ws/golden-bell/{ev.id}/",
            "query_string": qs_cl,
            "headers": _headers(),
            "client": ("127.0.0.1", 55003),
            "url_route": {"args": (), "kwargs": {"event_id": ev.id}},
        }
        with mock.patch("channels.consumer.get_channel_layer", return_value=_FailingChannelLayer()):
            app_cl = gb_consumers.GoldenBellConsumer.as_asgi()
            task_cl = asyncio.create_task(app_cl(scope_cl, _recv_cl, _send_cl))
            await asyncio.wait_for(connected_cl.wait(), timeout=2.0)
            await asyncio.sleep(0.05)
            assert ws_runtime.active_count() == 1
            assert len(hub._events.get(ev.id, set())) == 1
            assert len(joined_groups) == 1

            fail_channel.set()
            with pytest.raises(RedisConnectionError, match="redis channel layer connection reset"):
                await task_cl

        assert discarded_groups == joined_groups
        assert ws_runtime.active_count() == 0
        assert dict(ws_runtime._ip_counts) == {}
        assert len(hub._events.get(ev.id, set())) == 0

        # Drain finishes immediately with 0 remaining connections
        t0 = time.monotonic()
        assert await ws_runtime.drain(timeout_sec=2.0) == 0
        assert time.monotonic() - t0 < 0.5
    finally:
        ws_runtime.reset_for_tests()
        campus_presence.reset_for_tests()
        await close_async_redis()

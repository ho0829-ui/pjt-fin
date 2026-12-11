"""F-RT integration tests for goldenbell: shared IP cap (campus+gb) and SIGTERM draining 1012."""

from __future__ import annotations

import asyncio
import secrets
from typing import Any

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.test import override_settings

from apps.accounts.models import User
from apps.campus.presence import campus_presence
from apps.common.redis import close_async_redis, get_redis
from apps.common.ws.codes import CLOSE_SERVER_RESTART
from apps.common.ws.runtime import ws_runtime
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

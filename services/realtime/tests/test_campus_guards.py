"""Admission and protocol guards on /rt/v1/campus: Origin, per-IP cap, messages, rate, idle."""

import asyncio

import pytest
from tests.conftest import (
    ORIGIN,
    expect_close,
    fast_config,
    send_json,
    wait_presence,
    ws_connect,
)
from websockets.exceptions import InvalidStatus

from app.ws.codes import CloseCode


@pytest.mark.parametrize("origin", [None, "http://evil.test", "null", "http://web.test:8080"])
async def test_handshake_without_matching_origin_is_403(server_factory, origin) -> None:
    async with server_factory() as srv:
        with pytest.raises(InvalidStatus) as excinfo:
            await ws_connect(srv.url(), origin=origin)
        assert excinfo.value.response.status_code == 403
        assert srv.runtime.stats.rejected["origin"] == 1
        assert srv.runtime.manager.count() == 0


async def test_matching_origin_is_case_insensitive(server_factory) -> None:
    async with server_factory() as srv:
        ws = await ws_connect(srv.url(), origin=ORIGIN.upper())
        await wait_presence(ws, lambda m: m["total"] == 1)
        await ws.close()


async def test_connections_per_ip_cap(server_factory, trusted_hops) -> None:
    async with server_factory(config=fast_config(max_connections_per_ip=2)) as srv:
        first = await ws_connect(srv.url(), ip="198.51.100.7")
        second = await ws_connect(srv.url(), ip="198.51.100.7")
        third = await ws_connect(srv.url(), ip="198.51.100.7")
        assert await expect_close(third) == (CloseCode.RATE_LIMITED, "too_many_connections")
        other = await ws_connect(srv.url(), ip="203.0.113.9")  # another client IP is fine
        await wait_presence(other, lambda m: m["total"] == 3)

        await first.close()
        await asyncio.sleep(0.1)
        again = await ws_connect(srv.url(), ip="198.51.100.7")  # a slot freed up
        await wait_presence(again, lambda m: m["total"] == 3)
        assert srv.runtime.stats.rejected["too_many_connections"] == 1
        for ws in (second, other, again):
            await ws.close()


async def test_zero_means_no_per_ip_cap(server_factory, trusted_hops) -> None:
    async with server_factory(config=fast_config(max_connections_per_ip=0)) as srv:
        clients = [await ws_connect(srv.url(), ip="198.51.100.7") for _ in range(5)]
        await wait_presence(clients[-1], lambda m: m["total"] == 5)
        for ws in clients:
            await ws.close()


@pytest.mark.parametrize(
    "frame",
    [
        "not json",
        "[1, 2]",
        '"move"',
        '{"building_slug": "os"}',
        '{"type": "answer", "seq": 1}',  # golden bell type on the campus route
        '{"type": "presence"}',  # server -> client type
        '{"type": "move"}',
        '{"type": "move", "building_slug": "Bad Slug"}',
        '{"type": "move", "building_slug": 5}',
        '{"type": "move", "building_slug": NaN}',
        "[" * 900,
        b"\x00\x01",
    ],
)
async def test_bad_message_closes_with_4400(server_factory, frame) -> None:
    async with server_factory() as srv:
        ws = await ws_connect(srv.url())
        await ws.send(frame)
        assert await expect_close(ws) == (CloseCode.BAD_MESSAGE, "bad_message")
        await asyncio.sleep(0.05)
        assert srv.runtime.manager.count() == 0


@pytest.mark.parametrize("size", [1025, 10_000])  # app limit 1 KiB / uvicorn frame limit 4 KiB
async def test_oversize_message_closes_with_1009(server_factory, size) -> None:
    async with server_factory() as srv:
        ws = await ws_connect(srv.url())
        padding = "x" * size
        await ws.send(f'{{"type":"ping","pad":"{padding}"}}')
        code, _reason = await expect_close(ws)
        assert code == CloseCode.MESSAGE_TOO_BIG


async def test_message_at_the_limit_is_accepted(server_factory) -> None:
    async with server_factory() as srv:
        ws = await ws_connect(srv.url())
        head = '{"type":"ping","pad":"'
        await ws.send(head + "x" * (1024 - len(head) - 2) + '"}')
        await wait_presence(ws, lambda m: m["total"] == 1)
        await ws.close()


async def test_message_flood_closes_with_4429(server_factory) -> None:
    config = fast_config(rate_capacity=3.0, rate_refill_per_sec=0.1)
    async with server_factory(config=config) as srv:
        ws = await ws_connect(srv.url())
        for _ in range(5):
            await send_json(ws, {"type": "move", "building_slug": "os"})
        assert await expect_close(ws) == (CloseCode.RATE_LIMITED, "rate_limited")


async def test_idle_connection_closes_with_4408_and_ping_keeps_it(server_factory) -> None:
    async with server_factory(config=fast_config(idle_timeout_sec=0.5)) as srv:
        silent = await ws_connect(srv.url())
        talker = await ws_connect(srv.url())

        async def keep_pinging() -> None:
            for _ in range(8):
                await send_json(talker, {"type": "ping"})
                await asyncio.sleep(0.2)

        pinger = asyncio.create_task(keep_pinging())
        assert await expect_close(silent, timeout=2) == (CloseCode.IDLE_TIMEOUT, "idle_timeout")
        await pinger
        # 1.6s of pings, well past the 0.5s idle timeout: still open and counted alone
        await wait_presence(talker, lambda m: m["total"] == 1)
        assert srv.runtime.stats.closed["idle_timeout"] == 1
        await talker.close()

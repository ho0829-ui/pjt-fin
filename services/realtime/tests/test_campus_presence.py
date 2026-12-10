"""Presence counts: 1-second batches, per-server hashes summed across servers, stale servers."""

import asyncio
import json
import logging
import time
from types import SimpleNamespace

import pytest
from redis.asyncio import Redis
from tests.conftest import ORIGIN, fast_config, send_json, wait_presence, ws_connect

from app.campus.presence import ROUTE, TOTAL_FIELD, CampusPresence
from app.settings import PRESENCE_WINDOW_MS, TICK_SEC, RealtimeConfig
from campus_common.redis import PRESENCE_INST_TTL_SEC, PRESENCE_INSTANCES_KEY, presence_inst_key


def test_defaults_match_spec() -> None:
    config = RealtimeConfig(allowed_origin=ORIGIN)
    assert TICK_SEC == config.tick_sec == 1.0  # 1-second batches
    assert PRESENCE_WINDOW_MS == config.presence_window_ms == PRESENCE_INST_TTL_SEC * 1000 == 10_000


async def test_two_clients_move_and_presence_arrives_within_one_tick(server_factory) -> None:
    # default timings (1s tick, 10s window): only the Redis DB and Origin are test values
    async with server_factory(config=RealtimeConfig(allowed_origin=ORIGIN)) as srv:
        a = await ws_connect(srv.url())
        b = await ws_connect(srv.url())
        try:
            await send_json(a, {"type": "move", "building_slug": "os"})
            await send_json(b, {"type": "move", "building_slug": "network"})
            moved_at = time.monotonic()
            expected = {"type": "presence", "counts": {"network": 1, "os": 1}, "total": 2}
            got_a = await wait_presence(a, lambda m: m == expected, timeout=1.5)
            elapsed = time.monotonic() - moved_at
            got_b = await wait_presence(b, lambda m: m == expected, timeout=1.5)
            assert got_a == got_b == expected
            assert elapsed <= TICK_SEC + 0.25, elapsed

            # leaving a building (null) keeps the visitor in total
            await send_json(a, {"type": "move", "building_slug": None})
            await wait_presence(b, lambda m: m["counts"] == {"network": 1} and m["total"] == 2)
        finally:
            await a.close()
            await b.close()


async def test_new_client_gets_last_presence_immediately(server_factory) -> None:
    async with server_factory() as srv:
        a = await ws_connect(srv.url())
        await send_json(a, {"type": "move", "building_slug": "db"})
        await wait_presence(a, lambda m: m["counts"] == {"db": 1})
        b = await ws_connect(srv.url())
        first = await wait_presence(b, lambda m: True, timeout=0.05)  # before the next tick
        assert first["counts"] == {"db": 1}
        await a.close()
        await b.close()


async def test_two_servers_are_summed(server_factory, redis: Redis) -> None:
    async with (
        server_factory(instance_id="rt-test-a") as srv_a,
        server_factory(instance_id="rt-test-b") as srv_b,
    ):
        a1 = await ws_connect(srv_a.url())
        b1 = await ws_connect(srv_b.url())
        b2 = await ws_connect(srv_b.url())
        await send_json(a1, {"type": "move", "building_slug": "os"})
        await send_json(b1, {"type": "move", "building_slug": "os"})
        await send_json(b2, {"type": "move", "building_slug": "hall"})

        def summed(m: dict) -> bool:
            return m["counts"] == {"hall": 1, "os": 2} and m["total"] == 3

        await wait_presence(a1, summed)
        await wait_presence(b1, summed)

        members = await redis.zrange(PRESENCE_INSTANCES_KEY, 0, -1)
        assert sorted(members) == ["rt-test-a", "rt-test-b"]
        assert await redis.hgetall(presence_inst_key("rt-test-a")) == {TOTAL_FIELD: "1", "os": "1"}
        assert await redis.hgetall(presence_inst_key("rt-test-b")) == {
            TOTAL_FIELD: "2",
            "os": "1",
            "hall": "1",
        }
        ttl_ms = await redis.pttl(presence_inst_key("rt-test-a"))
        assert 0 < ttl_ms <= 1000  # TTL = window (10s in production)
        for ws in (a1, b1, b2):
            await ws.close()


async def test_server_that_stops_refreshing_drops_out_after_the_window(
    server_factory, redis: Redis
) -> None:
    async with (
        server_factory(instance_id="rt-test-a") as srv_a,
        server_factory(instance_id="rt-test-b") as srv_b,
    ):
        a1 = await ws_connect(srv_a.url())
        b1 = await ws_connect(srv_b.url())
        await send_json(a1, {"type": "move", "building_slug": "os"})
        await send_json(b1, {"type": "move", "building_slug": "ds"})
        await wait_presence(a1, lambda m: m["total"] == 2)

        # B freezes: its connections stay but it stops writing to Redis
        ticker = srv_b.runtime.ticker_task
        assert ticker is not None
        ticker.cancel()
        await asyncio.gather(ticker, return_exceptions=True)
        frozen_at = time.monotonic()

        await wait_presence(
            a1, lambda m: m == {"type": "presence", "counts": {"os": 1}, "total": 1}, timeout=3
        )
        assert time.monotonic() - frozen_at >= 0.8  # not before the window (1s here) passed
        # A's next tick removed the stale member; B's hash expires by its own TTL
        await asyncio.sleep(0.2)
        assert await redis.zscore(PRESENCE_INSTANCES_KEY, "rt-test-b") is None
        assert await redis.exists(presence_inst_key("rt-test-b")) == 0
        await a1.close()
        await b1.close()


async def test_stale_entry_from_a_dead_server_is_ignored_and_cleaned(
    server_factory, redis: Redis
) -> None:
    sec, usec = await redis.time()
    old_ms = sec * 1000 + usec // 1000 - 20_000
    await redis.zadd(PRESENCE_INSTANCES_KEY, {"rt-ghost": old_ms})
    await redis.hset(presence_inst_key("rt-ghost"), mapping={TOTAL_FIELD: 50, "os": 50})
    async with server_factory(instance_id="rt-test-a") as srv:
        a = await ws_connect(srv.url())
        msg = await wait_presence(a, lambda m: m["total"] == 1)
        assert msg["counts"] == {}
        assert await redis.zscore(PRESENCE_INSTANCES_KEY, "rt-ghost") is None
        await a.close()


async def test_unknown_slug_counts_as_outside(server_factory) -> None:
    async with server_factory() as srv:
        a = await ws_connect(srv.url())
        await send_json(a, {"type": "move", "building_slug": "nowhere"})
        msg = await wait_presence(a, lambda m: m["total"] == 1)
        assert msg["counts"] == {}
        await send_json(a, {"type": "ping"})  # still open
        await wait_presence(a, lambda m: m["total"] == 1)
        await a.close()


async def test_shutdown_leaves_the_sum_immediately(server_factory, redis: Redis) -> None:
    async with server_factory(instance_id="rt-test-a") as srv:
        a = await ws_connect(srv.url())
        await wait_presence(a, lambda m: m["total"] == 1)
        assert await redis.exists(presence_inst_key("rt-test-a")) == 1
        await srv.stop()
    assert await redis.zscore(PRESENCE_INSTANCES_KEY, "rt-test-a") is None
    assert await redis.exists(presence_inst_key("rt-test-a")) == 0


class _FakeManager:
    def __init__(self, buildings: list[str | None]) -> None:
        self.conns = [SimpleNamespace(state={"building": b}) for b in buildings]
        self.sent: list[tuple[str, str]] = []

    def connections(self, route: str | None = None) -> list[SimpleNamespace]:
        return list(self.conns)

    def count(self, route: str | None = None) -> int:
        return len(self.conns)

    def broadcast(self, route: str, text: str) -> int:
        self.sent.append((route, text))
        return len(self.conns)


async def test_redis_down_from_start_still_sends_local_presence(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """No last sum to resend: this server's own counts keep the 1 s heartbeat going, so
    clients do not reconnect every 5 s; the failure is logged once."""
    manager = _FakeManager(["os", "os", "network", None])
    presence = CampusPresence(
        instance_id="rt-test-down",
        config=fast_config(),
        manager=manager,  # type: ignore[arg-type]
    )
    dead = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.5)
    presence.bind(dead)
    caplog.set_level(logging.WARNING, logger="app.campus.presence")
    try:
        for _ in range(3):
            await presence.tick()
    finally:
        await dead.aclose()
    assert presence.snapshot is None  # a local count is never cached as the sum
    assert [route for route, _ in manager.sent] == [ROUTE] * 3
    assert json.loads(manager.sent[-1][1]) == {
        "type": "presence",
        "counts": {"network": 1, "os": 2},
        "total": 4,
    }
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and "sending this server's counts" in warnings[0].getMessage()

"""F-CTRL 1단계 관제실 (S24): GET /control-room/metrics, POST /control-room/cache-toggle."""

from __future__ import annotations

import logging
import socket
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from tests._fixtures import DbClient
from tests.test_control_room_support import (
    API,
    CtrlEnv,
    add_user,
    assert_matches_openapi,
    bearer,
    ctrl_env,
)

from app.repositories import control_room as repo
from app.repositories.content_admin import group_backlog
from app.response_cache import stats_key
from app.services import control_room as service
from campus_common import get_settings
from campus_common.models.golden_bell import GbEvent
from campus_common.redis import ai_budget_key, close_redis
from campus_common.time import service_date

METRICS = f"{API}/control-room/metrics"
TOGGLE = f"{API}/control-room/cache-toggle"


@pytest.fixture
async def env(db_client: DbClient, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[CtrlEnv]:
    async with ctrl_env(db_client, monkeypatch) as value:
        service._fallbacks.active.clear()
        yield value
    service._fallbacks.active.clear()


def _set(monkeypatch: pytest.MonkeyPatch, **values: str) -> None:
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


async def _metrics(env: CtrlEnv) -> dict[str, Any]:
    res = await env.client.get(METRICS)
    assert res.status_code == 200, res.text
    assert res.headers["Cache-Control"] == "public, max-age=5"
    body = res.json()
    assert_matches_openapi(body, "ControlRoomMetricsResponse")
    return body["data"]


async def _redis_ms(env: CtrlEnv) -> int:
    seconds, micros = await env.redis.time()
    return int(seconds) * 1000 + int(micros) // 1000


# --- metrics --------------------------------------------------------------------------------


async def test_metrics_redis_only_with_empty_stores(env: CtrlEnv) -> None:
    data = await _metrics(env)
    assert data["source"] == "redis_only"
    assert [s["name"] for s in data["services"]] == ["core", "ai", "realtime", "worker"]
    assert all(s["instances"] is None and s["up"] is None for s in data["services"])
    assert data["traffic"] == {"rps": None, "p95_ms": None, "error_rate": None}
    assert data["realtime"] == {
        "campus_online": 0,
        "golden_bell_online": None,
        "connections": None,
        "messages_per_sec": None,
    }
    assert data["cache"] == {
        "enabled": True,
        "disabled_until": None,
        "hit_rate": None,
        "toggle_available": False,
    }
    assert data["ai"] == {
        "mode": "mock",
        "llm_up": None,
        "tokens_today": 0,
        "budget_tokens": None,
        "cache_hit_rate": None,
    }
    # Streams and groups do not exist yet → 0 (D45 M9).
    assert data["queues"] == [
        {"stream": "events:attempt", "pending": 0, "dlq": 0},
        {"stream": "events:content", "pending": 0, "dlq": 0},
    ]
    assert data["golden_bell"] == {"live_event_id": None, "answers_per_sec": None}


async def test_metrics_reads_redis_and_the_live_event(
    env: CtrlEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, AI_DAILY_BUDGET_TOKENS="5000", CONTROL_ROOM_DEMO="1")
    redis = env.redis
    now = await _redis_ms(env)
    # campus: two fresh servers + one that stopped 30 s ago (not counted)
    await redis.zadd("presence:instances", {"rt-a": now - 1000, "rt-b": now, "rt-old": now - 30000})
    await redis.hset("presence:inst:rt-a", mapping={"_total": 3, "os": 2})
    await redis.hset("presence:inst:rt-b", mapping={"_total": 4})
    await redis.hset("presence:inst:rt-old", mapping={"_total": 100})
    # golden bell: live event in the DB, per-server stats
    event = GbEvent(title="12월 골든벨", scheduled_at=datetime.now(UTC), status="live")
    ended = GbEvent(title="지난 회차", scheduled_at=datetime.now(UTC), status="ended")
    env.session.add_all([ended, event])
    await env.session.commit()
    await redis.zadd(f"gb:{event.id}:instances", {"rt-a": now, "rt-old": now - 20000})
    await redis.hset(
        f"gb:{event.id}:stats:rt-a", mapping={"online": 40, "answers_per_sec": 12.5, "p95_ms": 9}
    )
    await redis.hset(f"gb:{event.id}:stats:rt-old", mapping={"online": 999, "answers_per_sec": 1})
    # AI tokens today (KST service date)
    await redis.set(ai_budget_key(service_date()), 1234)
    # events:content: 3 messages, 1 delivered and not acked (pending 1, lag 2) + 2 in the DLQ
    await redis.xgroup_create("events:content", "content-sync", id="0", mkstream=True)
    for _ in range(3):
        await redis.xadd("events:content", {"type": "sync"})
    await redis.xreadgroup("content-sync", "w1", {"events:content": ">"}, count=1)
    await redis.xadd("dlq:events:content", {"reason": "x"})
    await redis.xadd("dlq:events:content", {"reason": "y"})
    # response cache counters: 3 hits / 1 miss in the last minute, an old bucket ignored
    bucket = env.bucket
    await redis.hset(stats_key(bucket), mapping={"hit": 2, "miss": 1})
    await redis.hset(stats_key(bucket - 2), mapping={"hit": 1})
    await redis.hset(stats_key(bucket - 30), mapping={"miss": 50})

    data = await _metrics(env)
    assert data["realtime"]["campus_online"] == 7
    assert data["realtime"]["golden_bell_online"] == 40
    assert data["golden_bell"] == {"live_event_id": event.id, "answers_per_sec": 12.5}
    assert data["ai"]["tokens_today"] == 1234 and data["ai"]["budget_tokens"] == 5000
    assert data["queues"] == [
        {"stream": "events:attempt", "pending": 0, "dlq": 0},
        {"stream": "events:content", "pending": 3, "dlq": 2},
    ]
    assert data["cache"]["hit_rate"] == 0.75
    assert data["cache"]["toggle_available"] is True


async def test_live_event_without_servers_is_zero(env: CtrlEnv) -> None:
    event = GbEvent(title="방금 시작", scheduled_at=datetime.now(UTC), status="live")
    env.session.add(event)
    await env.session.commit()
    data = await _metrics(env)
    assert data["realtime"]["golden_bell_online"] == 0
    assert data["golden_bell"] == {"live_event_id": event.id, "answers_per_sec": 0.0}


async def test_metrics_are_cached_for_five_seconds(env: CtrlEnv) -> None:
    first = await _metrics(env)
    await env.redis.set(ai_budget_key(service_date()), 77)
    second = await _metrics(env)
    assert second == first  # served from cache:control_room:metrics
    ttl = await env.redis.ttl(service.METRICS_CACHE_KEY)
    assert 0 < ttl <= 5
    await env.redis.delete(service.METRICS_CACHE_KEY)
    assert (await _metrics(env))["ai"]["tokens_today"] == 77


async def test_redis_command_failures_use_fallbacks_once(
    env: CtrlEnv, caplog: pytest.LogCaptureFixture
) -> None:
    redis = env.redis
    # Wrong key types make single commands fail inside the pipeline (WRONGTYPE).
    await redis.set("presence:instances", "oops")  # campus_online → 0
    await redis.hset(ai_budget_key(service_date()), mapping={"x": 1})  # tokens_today → 0
    await redis.set("dlq:events:attempt", "oops")  # one of two fails → 0
    await redis.set("events:content", "oops")  # XINFO fails …
    await redis.set("dlq:events:content", "oops")  # … and XLEN fails → stream left out
    await redis.set(stats_key(env.bucket), "oops")  # hit_rate → null

    caplog.set_level(logging.WARNING, logger="app.services.control_room")
    data = await _metrics(env)
    assert data["realtime"]["campus_online"] == 0
    assert data["ai"]["tokens_today"] == 0
    assert data["queues"] == [{"stream": "events:attempt", "pending": 0, "dlq": 0}]
    assert data["cache"]["hit_rate"] is None
    warned = [r.getMessage() for r in caplog.records]
    assert any("campus_online" in m for m in warned)
    assert any("tokens_today" in m for m in warned)

    caplog.clear()
    await redis.delete(service.METRICS_CACHE_KEY)
    await _metrics(env)
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []  # not repeated


async def test_redis_down_still_answers_200(env: CtrlEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    await close_redis()
    _set(monkeypatch, REDIS_URL=f"redis://127.0.0.1:{port}/0")
    data = await _metrics(env)
    assert data["realtime"]["campus_online"] == 0
    assert data["ai"]["tokens_today"] == 0
    assert data["cache"]["enabled"] is True and data["cache"]["hit_rate"] is None
    assert data["queues"] == []
    await close_redis()


async def test_redis_down_is_one_attempt(env: CtrlEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    """The first read fails → no further Redis round (one timeout per poll, not four)."""
    calls: list[str] = []

    async def spy(*args: Any, **kwargs: Any) -> Any:
        calls.append("read_redis")
        raise AssertionError("must not be called")

    monkeypatch.setattr(repo, "read_redis", spy)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    await close_redis()
    _set(monkeypatch, REDIS_URL=f"redis://127.0.0.1:{port}/0")
    data = await _metrics(env)
    assert calls == []
    assert data["queues"] == [] and data["realtime"]["campus_online"] == 0
    await close_redis()


class _DownPipeline:
    def __init__(self, counter: list[int]) -> None:
        self.counter = counter

    async def __aenter__(self) -> _DownPipeline:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    def __getattr__(self, name: str) -> Any:
        return lambda *args, **kwargs: self

    async def execute(self, raise_on_error: bool = True) -> list[Any]:
        self.counter.append(1)
        raise ConnectionError("connection refused")


class _DownRedis:
    def __init__(self) -> None:
        self.executed: list[int] = []

    def pipeline(self, transaction: bool = True) -> _DownPipeline:
        return _DownPipeline(self.executed)


async def test_read_redis_stops_after_a_lost_connection() -> None:
    redis = _DownRedis()
    readings = await repo.read_redis(redis, live_event=7)  # type: ignore[arg-type]
    assert redis.executed == [1]  # round 1 only
    assert readings.reachable is False
    assert readings.failures == {"connection"}
    assert all(q.pending is None and q.dlq is None for q in readings.queues)


async def test_toggle_during_a_slow_computation_is_not_cached(
    env: CtrlEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A poll that read the switch before a toggle must not store the old value afterwards."""
    real_read = repo.read_redis

    async def slow_read(redis: Any, *, live_event: int | None) -> repo.RedisReadings:
        readings = await real_read(redis, live_event=live_event)  # sees the cache on
        # The toggle lands while this poll is still computing (it already dropped the cache).
        await service.toggle_cache(redis, enabled=False, duration_sec=30)
        return readings

    monkeypatch.setattr(repo, "read_redis", slow_read)
    stale = await _metrics(env)
    assert stale["cache"]["enabled"] is True  # this in-flight answer is old …
    assert await env.redis.exists(service.METRICS_CACHE_KEY) == 0  # … but was not stored
    assert await env.redis.get(service.METRICS_GEN_KEY) == "1"

    monkeypatch.setattr(repo, "read_redis", real_read)
    fresh = await _metrics(env)
    assert fresh["cache"]["enabled"] is False  # the next poll shows the switch
    assert await env.redis.exists(service.METRICS_CACHE_KEY) == 1  # and caches again


def test_group_backlog_treats_null_lag_as_zero() -> None:
    groups = [
        {"name": "other", "lag": 9, "pending": 9},
        {"name": "content-sync", "lag": None, "pending": 2},
    ]
    assert group_backlog(groups, "content-sync") == 2
    assert group_backlog(groups, "missing") == 0
    assert group_backlog([{"name": "advisor", "lag": 4, "pending": 1}], "advisor") == 5


# --- cache toggle ---------------------------------------------------------------------------


async def test_toggle_check_order(env: CtrlEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    body = {"cache_enabled": False}
    res = await env.client.post(TOGGLE, json=body)
    assert res.status_code == 401
    researcher = await add_user(env.session)
    res = await env.client.post(TOGGLE, json=body, headers=bearer(researcher))
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"
    assert res.json()["error"]["details"] == {}  # not the demo reason
    admin = await add_user(env.session, role="admin")
    res = await env.client.post(TOGGLE, json=body, headers=bearer(admin))
    assert res.status_code == 403
    assert res.json()["error"]["details"] == {"reason": "demo_only"}
    assert await env.redis.exists("control:cache_off") == 0
    # The demo flag never shows before authentication.
    _set(monkeypatch, CONTROL_ROOM_DEMO="1")
    assert (await env.client.post(TOGGLE, json=body)).status_code == 401


async def test_toggle_off_and_on(env: CtrlEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, CONTROL_ROOM_DEMO="1")
    admin = bearer(await add_user(env.session, role="admin"))
    before = await _metrics(env)
    assert before["cache"]["enabled"] is True

    res = await env.client.post(TOGGLE, json={"cache_enabled": False}, headers=admin)
    assert res.status_code == 200, res.text
    assert_matches_openapi(res.json(), "CacheToggleResponse")
    state = res.json()["data"]
    changed = datetime.fromisoformat(state["changed_at"])
    until = datetime.fromisoformat(state["disabled_until"])
    assert state["enabled"] is False and until - changed == timedelta(seconds=30)
    assert 25 <= await env.redis.ttl("control:cache_off") <= 30
    # The metrics cache was dropped: the next poll shows the switch at once.
    after = await _metrics(env)
    assert after["cache"]["enabled"] is False
    shown = datetime.fromisoformat(after["cache"]["disabled_until"])
    assert abs((shown - until).total_seconds()) < 2

    res = await env.client.post(
        TOGGLE, json={"cache_enabled": False, "duration_sec": 10}, headers=admin
    )
    assert 0 < await env.redis.ttl("control:cache_off") <= 10

    res = await env.client.post(TOGGLE, json={"cache_enabled": True}, headers=admin)
    assert res.status_code == 200
    assert res.json()["data"]["enabled"] is True
    assert res.json()["data"]["disabled_until"] is None
    assert await env.redis.exists("control:cache_off") == 0
    assert (await _metrics(env))["cache"] == {**before["cache"], "toggle_available": True}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"cache_enabled": "false"},
        {"cache_enabled": False, "duration_sec": 9},
        {"cache_enabled": False, "duration_sec": 121},
        {"cache_enabled": False, "extra": 1},
    ],
)
async def test_toggle_validation(
    env: CtrlEnv, monkeypatch: pytest.MonkeyPatch, body: dict[str, Any]
) -> None:
    _set(monkeypatch, CONTROL_ROOM_DEMO="1")
    admin = bearer(await add_user(env.session, role="admin"))
    res = await env.client.post(TOGGLE, json=body, headers=admin)
    assert res.status_code == 400
    assert await env.redis.exists("control:cache_off") == 0


async def test_toggle_duration_upper_bound(env: CtrlEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, CONTROL_ROOM_DEMO="1")
    admin = bearer(await add_user(env.session, role="admin"))
    res = await env.client.post(
        TOGGLE, json={"cache_enabled": False, "duration_sec": 120}, headers=admin
    )
    assert res.status_code == 200, res.text
    state = res.json()["data"]
    until = datetime.fromisoformat(state["disabled_until"])
    assert until - datetime.fromisoformat(state["changed_at"]) == timedelta(seconds=120)
    assert 115 <= await env.redis.ttl("control:cache_off") <= 120


@pytest.mark.parametrize(
    "body",
    [
        {"cache_enabled": False, "duration_sec": 121},
        {"cache_enabled": "false"},
        {},
    ],
)
async def test_toggle_auth_comes_before_validation(env: CtrlEnv, body: dict[str, Any]) -> None:
    """An invalid body still gets 401 → 403 → 403 demo_only first (check order, D45 M10)."""
    res = await env.client.post(TOGGLE, json=body)
    assert res.status_code == 401
    researcher = bearer(await add_user(env.session))
    res = await env.client.post(TOGGLE, json=body, headers=researcher)
    assert res.status_code == 403 and res.json()["error"]["details"] == {}
    admin = bearer(await add_user(env.session, role="admin"))
    res = await env.client.post(TOGGLE, json=body, headers=admin)
    assert res.status_code == 403
    assert res.json()["error"]["details"] == {"reason": "demo_only"}

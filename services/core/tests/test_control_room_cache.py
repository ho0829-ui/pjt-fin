"""Public GET response cache (F-CTRL 1단계): hit, auth bypass, cache_off no-store, errors."""

from __future__ import annotations

import socket
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from sqlalchemy import update
from tests._fixtures import DbClient
from tests.test_control_room_support import API, CtrlEnv, add_user, bearer, ctrl_env

from app.main import app
from app.response_cache import (
    CACHED_ROUTES,
    TTL_SEC,
    install_response_cache,
    is_cached_route,
    response_cache_key,
    stats_bucket,
    stats_key,
)
from campus_common import get_settings
from campus_common.models import Building, Experiment, ExperimentType
from campus_common.redis import close_redis

DOCS = f"{API}/library/docs"


@pytest.fixture
async def env(db_client: DbClient, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[CtrlEnv]:
    state = app.state.response_cache
    async with ctrl_env(db_client, monkeypatch) as value:
        state.enabled = True  # a real server turns it on in the lifespan
        try:
            yield value
        finally:
            state.enabled = False


async def _seed(env: CtrlEnv) -> None:
    building = Building(
        slug="os",
        kind="lab",
        name="운영체제 연구동",
        status="open",
        map_slot="lab-1",
        color="#F28C38",
    )
    env.session.add_all([building, ExperimentType(key="panel", name="패널", config_schema={})])
    await env.session.flush()
    env.session.add(
        Experiment(
            slug="threads",
            building_id=building.id,
            type_key="panel",
            title="스레드",
            config={},
            difficulty=1,
            content_path="content/os/threads.md",
            content_hash="0" * 64,
            status="published",
        )
    )
    await env.session.commit()


async def _rename(env: CtrlEnv, title: str) -> None:
    await env.session.execute(update(Experiment).values(title=title))
    await env.session.commit()


async def _stats(env: CtrlEnv) -> dict[str, str]:
    return await env.redis.hgetall(stats_key(stats_bucket()))


async def test_second_request_is_served_from_the_cache(env: CtrlEnv) -> None:
    await _seed(env)
    first = await env.client.get(DOCS)
    assert first.status_code == 200 and first.headers["X-Cache"] == "MISS"
    await _rename(env, "바뀐 제목")
    second = await env.client.get(DOCS)
    assert second.headers["X-Cache"] == "HIT"
    assert second.json() == first.json()  # stale on purpose: served from Redis
    assert second.headers["content-type"] == first.headers["content-type"]
    assert second.headers["X-Trace-Id"] != first.headers["X-Trace-Id"]
    key = response_cache_key(DOCS, b"")
    assert key == "cache:resp:/api/v1/library/docs"
    assert 0 < await env.redis.ttl(key) <= TTL_SEC
    assert await _stats(env) == {"hit": "1", "miss": "1"}
    await env.redis.delete(key)
    third = await env.client.get(DOCS)
    assert third.headers["X-Cache"] == "MISS"
    assert third.json()["data"]["buildings"][0]["docs"][0]["title"] == "바뀐 제목"


async def test_query_order_does_not_matter(env: CtrlEnv) -> None:
    await _seed(env)
    assert (await env.client.get(f"{DOCS}?b=2&a=1")).headers["X-Cache"] == "MISS"
    assert (await env.client.get(f"{DOCS}?a=1&b=2")).headers["X-Cache"] == "HIT"
    assert await env.redis.exists("cache:resp:/api/v1/library/docs?a=1&b=2") == 1


async def test_requests_with_authorization_are_not_cached(env: CtrlEnv) -> None:
    await _seed(env)
    token = await add_user(env.session)
    res = await env.client.get(DOCS, headers=bearer(token))
    assert res.status_code == 200 and res.headers["X-Cache"] == "BYPASS"
    assert await env.redis.exists(response_cache_key(DOCS, b"")) == 0
    await env.client.get(DOCS)  # anonymous fills the cache …
    res = await env.client.get(DOCS, headers=bearer(token))
    assert res.headers["X-Cache"] == "BYPASS"  # … but an authorized request never reads it
    assert await _stats(env) == {"miss": "1"}


async def test_errors_are_not_cached(env: CtrlEnv) -> None:
    for _ in range(2):
        res = await env.client.get(f"{DOCS}/no-such-doc")
        assert res.status_code == 404 and res.headers["X-Cache"] == "MISS"
    assert await env.redis.exists(response_cache_key(f"{DOCS}/no-such-doc", b"")) == 0


async def test_cache_off_bypasses_with_no_store(env: CtrlEnv) -> None:
    await _seed(env)
    await env.client.get(DOCS)  # cached
    await env.redis.set("control:cache_off", "x", ex=30)
    await _rename(env, "끈 동안 바뀜")
    res = await env.client.get(DOCS)
    assert res.headers["X-Cache"] == "BYPASS"
    assert res.headers["Cache-Control"] == "no-store"
    assert res.json()["data"]["buildings"][0]["docs"][0]["title"] == "끈 동안 바뀜"
    await env.redis.delete(response_cache_key(DOCS, b""))
    await env.client.get(DOCS)
    assert await env.redis.exists(response_cache_key(DOCS, b"")) == 0  # nothing stored
    assert await _stats(env) == {"miss": "3"}  # served while off counts as a miss
    # 404 during cache_off also carries no-store.
    res = await env.client.get(f"{DOCS}/missing")
    assert res.status_code == 404 and res.headers["Cache-Control"] == "no-store"


async def test_other_routes_are_untouched(env: CtrlEnv) -> None:
    res = await env.client.get(f"{API}/control-room/metrics")
    assert "X-Cache" not in res.headers
    assert res.headers["Cache-Control"] == "public, max-age=5"
    res = await env.client.get(f"{API}/experiments/threads/progress")
    assert "X-Cache" not in res.headers  # login API, not a public read


async def test_redis_down_serves_without_cache(
    env: CtrlEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed(env)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    await close_redis()
    monkeypatch.setenv("REDIS_URL", f"redis://127.0.0.1:{port}/0")
    get_settings.cache_clear()
    res = await env.client.get(DOCS)
    assert res.status_code == 200 and "X-Cache" not in res.headers
    await close_redis()


async def test_disabled_until_the_lifespan_starts(env: CtrlEnv) -> None:
    app.state.response_cache.enabled = False
    await _seed(env)
    res = await env.client.get(DOCS)
    assert "X-Cache" not in res.headers
    assert await env.redis.exists(response_cache_key(DOCS, b"")) == 0

    other = FastAPI()
    state = install_response_cache(other)
    assert state.enabled is False
    async with other.router.lifespan_context(other):
        assert state.enabled is True
    assert state.enabled is False


def test_cached_routes_are_the_contract_list() -> None:
    assert len(CACHED_ROUTES) == 8
    for path in (
        "/campus/map",
        "/buildings/os",
        "/experiments/cpu-scheduling",
        "/experiments/cpu-scheduling/questions",
        "/concepts",
        "/concepts/round-robin",
        "/library/docs",
        "/library/docs/cpu-scheduling",
    ):
        assert is_cached_route(API + path), path
    for path in (
        "/experiments/cpu-scheduling/progress",
        "/golden-bell/events",
        "/control-room/metrics",
        "/library/search",
        "/library/docs/a/b",
    ):
        assert not is_cached_route(API + path), path
    long_key = response_cache_key(DOCS, ("x=" + "a" * 500).encode())
    assert long_key.startswith("cache:resp:h:") and len(long_key) < 100

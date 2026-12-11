"""Public GET response cache (F-CTRL 1단계): hit, auth bypass, cache_off no-store, errors,
query allow-list, and the storage limits (Set-Cookie, body size, GET only)."""

from __future__ import annotations

import socket
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy import update
from tests._fixtures import DbClient
from tests.test_control_room_support import API, CtrlEnv, add_user, bearer, ctrl_env

from app.main import app
from app.response_cache import (
    CACHED_ROUTES,
    MAX_BODY_BYTES,
    TTL_SEC,
    install_response_cache,
    is_cached_route,
    response_cache_key,
    stats_key,
)
from campus_common import get_settings
from campus_common.models import Building, Experiment, ExperimentType
from campus_common.redis import close_redis

DOCS = f"{API}/library/docs"
CONCEPTS = f"{API}/concepts"


@pytest.fixture
async def env(db_client: DbClient, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[CtrlEnv]:
    state = app.state.response_cache
    async with ctrl_env(db_client, monkeypatch) as value:
        state.enabled = True  # a real server turns it on in the lifespan
        try:
            yield value
        finally:
            state.enabled = False


@pytest.fixture
async def stub(env: CtrlEnv) -> AsyncIterator[httpx.AsyncClient]:
    """The cache in front of stand-in routes: ``/concepts`` with its ``building_slug``
    filter, a response with a cookie, and bodies at and over the size limit."""
    app_ = FastAPI()
    calls: list[str | None] = []

    @app_.get(CONCEPTS)
    async def concepts(building_slug: str | None = None) -> dict[str, Any]:
        calls.append(building_slug)
        return {"building_slug": building_slug, "call": len(calls)}

    @app_.get(f"{API}/campus/map")
    async def campus_map(response: Response) -> dict[str, str]:
        response.set_cookie("seen", "1")
        return {"map": "ok"}

    @app_.get(f"{API}/library/docs/{{slug}}")
    async def doc(slug: str) -> PlainTextResponse:
        return PlainTextResponse("a" * (MAX_BODY_BYTES + (0 if slug == "fits" else 1)))

    install_response_cache(app_).enabled = True
    transport = httpx.ASGITransport(app=app_)
    async with httpx.AsyncClient(transport=transport, base_url="http://stub") as client:
        yield client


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
    return await env.redis.hgetall(stats_key(env.bucket))


async def _resp_keys(env: CtrlEnv) -> list[str]:
    return sorted([key async for key in env.redis.scan_iter(match="cache:resp:*")])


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


async def test_unknown_query_parameters_make_no_new_keys(env: CtrlEnv) -> None:
    """``?x=1``, ``?x=2`` … cannot fill Redis: parameters the route does not read are left
    out of the key (the handler ignores them, so the response is the same)."""
    await _seed(env)
    assert (await env.client.get(DOCS)).headers["X-Cache"] == "MISS"
    for i in range(25):
        res = await env.client.get(DOCS, params={"x": str(i), f"p{i}": "y" * i})
        assert res.status_code == 200 and res.headers["X-Cache"] == "HIT"
    assert await _resp_keys(env) == ["cache:resp:/api/v1/library/docs"]
    assert await _stats(env) == {"hit": "25", "miss": "1"}


async def test_concepts_building_slug_is_a_separate_key(
    env: CtrlEnv, stub: httpx.AsyncClient
) -> None:
    first = await stub.get(CONCEPTS, params={"building_slug": "os"})
    assert first.headers["X-Cache"] == "MISS" and first.json()["building_slug"] == "os"
    again = await stub.get(f"{CONCEPTS}?x=1&building_slug=os")  # unknown parameter dropped
    assert again.headers["X-Cache"] == "HIT" and again.json() == first.json()
    other = await stub.get(CONCEPTS, params={"building_slug": "network"})
    assert other.headers["X-Cache"] == "MISS" and other.json()["building_slug"] == "network"
    everything = await stub.get(CONCEPTS)
    assert everything.headers["X-Cache"] == "MISS" and everything.json()["building_slug"] is None
    longest = "a" * 64
    assert (await stub.get(CONCEPTS, params={"building_slug": longest})).headers[
        "X-Cache"
    ] == "MISS"
    assert (await stub.get(CONCEPTS, params={"building_slug": longest})).headers["X-Cache"] == "HIT"
    assert await _resp_keys(env) == [
        "cache:resp:/api/v1/concepts",
        f"cache:resp:/api/v1/concepts?building_slug={longest}",
        "cache:resp:/api/v1/concepts?building_slug=network",
        "cache:resp:/api/v1/concepts?building_slug=os",
    ]


@pytest.mark.parametrize(
    "query",
    [
        "building_slug=OS",  # not the slug pattern
        "building_slug=a--b",
        "building_slug=os%0A",  # trailing newline
        "building_slug=",
        "building_slug=" + "a" * 65,  # too long
        "building_slug=os&building_slug=db",  # given twice
    ],
)
async def test_bad_building_slug_bypasses_the_cache(
    env: CtrlEnv, stub: httpx.AsyncClient, query: str
) -> None:
    for _ in range(2):
        res = await stub.get(f"{CONCEPTS}?{query}")
        assert res.status_code == 200  # the handler still answers …
        assert res.headers["X-Cache"] == "BYPASS"  # … uncached
        assert "Cache-Control" not in res.headers  # no-store is only for the demo switch
    assert await _resp_keys(env) == []
    assert await _stats(env) == {}  # not counted as a miss either


async def test_set_cookie_responses_are_not_cached(env: CtrlEnv, stub: httpx.AsyncClient) -> None:
    for _ in range(2):
        res = await stub.get(f"{API}/campus/map")
        assert res.headers["X-Cache"] == "MISS" and "set-cookie" in res.headers
    assert await _resp_keys(env) == []


async def test_body_size_limit(env: CtrlEnv, stub: httpx.AsyncClient) -> None:
    over = f"{API}/library/docs/too-big"
    for _ in range(2):
        res = await stub.get(over)
        assert res.headers["X-Cache"] == "MISS" and len(res.content) == MAX_BODY_BYTES + 1
    assert await env.redis.exists(response_cache_key(over)) == 0
    fits = f"{API}/library/docs/fits"
    assert (await stub.get(fits)).headers["X-Cache"] == "MISS"
    res = await stub.get(fits)
    assert res.headers["X-Cache"] == "HIT" and len(res.content) == MAX_BODY_BYTES


async def test_head_requests_pass_through(env: CtrlEnv) -> None:
    await _seed(env)
    res = await env.client.head(DOCS)
    assert "X-Cache" not in res.headers
    assert await _resp_keys(env) == [] and await _stats(env) == {}
    assert (await env.client.get(DOCS)).headers["X-Cache"] == "MISS"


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
    assert await _stats(env) == {}  # only 200s count toward the hit rate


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
    # 404 during cache_off also carries no-store (and is not counted).
    res = await env.client.get(f"{DOCS}/missing")
    assert res.status_code == 404 and res.headers["Cache-Control"] == "no-store"
    assert await _stats(env) == {"miss": "3"}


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
    assert (
        response_cache_key(DOCS, ("x=" + "a" * 500).encode()) == "cache:resp:/api/v1/library/docs"
    )
    long_key = response_cache_key(f"{DOCS}/" + "a" * 300)
    assert long_key is not None
    assert long_key.startswith("cache:resp:h:") and len(long_key) < 100
    assert response_cache_key(f"{API}/library/search") is None  # not a cached route

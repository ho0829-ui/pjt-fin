"""building_slug allowlist: DB ``buildings`` slugs, refresh failures, never-loaded fallback."""

import asyncio
import os
from collections.abc import AsyncIterator
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy import insert
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from tests.conftest import send_json, wait_presence, ws_connect

from app.campus.buildings import BuildingSlugs, DbSlugLoader, is_valid_slug
from campus_common import get_settings
from campus_common.models.campus import Building


def _base_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        configured = get_settings().database_url
        url = configured.get_secret_value() if configured is not None else None
    if not url:
        pytest.skip("DATABASE_URL is not configured")
    return url


def _asyncpg_dsn(url: str, database: str) -> str:
    return (
        make_url(url)
        .set(drivername="postgresql", database=database)
        .render_as_string(hide_password=False)
    )


async def _admin(url: str, sql: str) -> None:
    conn = await asyncpg.connect(_asyncpg_dsn(url, "postgres"))
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


@pytest.fixture
async def buildings_db_url() -> AsyncIterator[str]:
    """A throwaway ``campus_test_rt_*`` database with only the ``buildings`` table."""
    base = _base_database_url()
    name = f"campus_test_rt_{uuid4().hex[:10]}"
    await _admin(base, f'CREATE DATABASE "{name}"')
    url = make_url(base).set(database=name).render_as_string(hide_password=False)
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Building.__table__.create)
            rows = [
                {"slug": slug, "kind": "lab", "name": slug, "status": "open", "map_slot": slug}
                for slug in ("os", "network", "interview-hall")
            ]
            await conn.execute(insert(Building), [{**row, "color": "#000000"} for row in rows])
        await engine.dispose()
        yield url
    finally:
        await engine.dispose()
        await _admin(base, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def test_slug_format() -> None:
    for good in ("os", "control-room", "a" * 64, "lab5"):
        assert is_valid_slug(good)
    for bad in ("", "OS", "-os", "a" * 65, "os ", "os/1", None, 5, "가"):
        assert not is_valid_slug(bad)


async def test_db_loader_reads_every_building(buildings_db_url: str) -> None:
    loader = DbSlugLoader(buildings_db_url)
    try:
        assert sorted(await loader()) == ["interview-hall", "network", "os"]
    finally:
        await loader.close()


async def test_refresh_failure_keeps_previous_list() -> None:
    calls = 0

    async def flaky() -> list[str]:
        nonlocal calls
        calls += 1
        if calls > 1:
            raise ConnectionError("db down")
        return ["os", "network"]

    slugs = BuildingSlugs(flaky, load_timeout_sec=1)
    assert slugs.resolve("os") is None  # never loaded yet -> outside
    assert await slugs.refresh()
    assert slugs.resolve("os") == "os"
    assert await slugs.refresh() is False
    assert slugs.resolve("os") == "os"  # previous list kept
    assert slugs.resolve("hall") is None
    assert slugs.resolve(None) is None


async def test_never_loaded_counts_everything_as_outside() -> None:
    async def hang() -> list[str]:
        await asyncio.sleep(10)
        return []

    slugs = BuildingSlugs(hang, load_timeout_sec=0.05)
    assert await slugs.refresh() is False
    assert slugs.slugs is None
    assert slugs.resolve("os") is None


async def test_server_uses_db_buildings(server_factory, buildings_db_url: str) -> None:
    async with server_factory(database_url=buildings_db_url) as srv:
        ws = await ws_connect(srv.url())
        await send_json(ws, {"type": "move", "building_slug": "interview-hall"})
        msg = await wait_presence(ws, lambda m: m["counts"] == {"interview-hall": 1})
        assert msg["total"] == 1
        await send_json(ws, {"type": "move", "building_slug": "hall"})  # not in this DB
        await wait_presence(ws, lambda m: m["counts"] == {} and m["total"] == 1)
        await ws.close()

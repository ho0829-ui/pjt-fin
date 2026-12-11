"""AI service DB/Redis fixtures (F-TA-3). Opt-in: only tests that use ``ta_env`` touch stores.

- Postgres: one migrated ``campus_test_ai_tpl_*`` template per session, cloned per test
  (``CREATE DATABASE … TEMPLATE``) and dropped afterwards. ``DATABASE_URL`` is switched
  (settings cache cleared, engine disposed) so app code using ``get_session_factory()``
  hits the clone. The main and worktree DBs are never written.
- Redis: the configured Redis (worktree DB locally, CI's otherwise) with keys no other run
  can produce: each test gets a random far-future service date (``ai:*:{date}``) and a
  random ``users.id`` start (``rl:ai_chat:{user}``, ``ai:usage:{user}:…``). Only those keys
  are deleted afterwards — never FLUSHDB.
- Env is set with monkeypatch, so CI (``ENV=test``) and local (``.env`` only) behave the same.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from tests.ta_helpers import TEST_JWT_SECRET, TaEnv, seed_content

from app.guard import quota
from app.main import app
from campus_common.config import get_settings
from campus_common.db import dispose_engine, get_session_factory
from campus_common.redis import close_redis, get_redis

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parents[2]
COMMON_DIR = REPO_ROOT / "packages" / "common"


def _base_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        configured = get_settings().database_url
        url = configured.get_secret_value() if configured is not None else None
    if not url:
        raise RuntimeError("DATABASE_URL must be set (env or .env) to run AI DB tests")
    return url


def _with_database(url: str, database: str) -> str:
    return make_url(url).set(database=database).render_as_string(hide_password=False)


def _admin_dsn(url: str) -> str:
    parsed = make_url(url).set(drivername="postgresql", database="postgres")
    return parsed.render_as_string(hide_password=False)


async def _admin(url: str, sql: str) -> None:
    conn = await asyncpg.connect(_admin_dsn(url))
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


@pytest.fixture(scope="session")
def base_database_url() -> str:
    return _base_database_url()


@pytest.fixture(scope="session")
def template_database(base_database_url: str) -> Iterator[str]:
    name = f"campus_test_ai_tpl_{uuid4().hex[:10]}"
    asyncio.run(_admin(base_database_url, f'CREATE DATABASE "{name}"'))
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=COMMON_DIR,
            env={**os.environ, "DATABASE_URL": _with_database(base_database_url, name)},
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr[-2000:]
        yield name
    finally:
        asyncio.run(_admin(base_database_url, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


async def _delete_test_keys(day: date, user_floor: int) -> None:
    redis = get_redis()
    stamp = day.strftime("%Y%m%d")
    doomed: list[str] = []
    async for key in redis.scan_iter(match=f"ai:*{stamp}", count=500):
        doomed.append(key)
    async for key in redis.scan_iter(match="rl:ai_chat:*", count=500):
        suffix = key.rsplit(":", 1)[-1]
        if suffix.isdigit() and user_floor <= int(suffix) < user_floor + 10_000:
            doomed.append(key)
    if doomed:
        await redis.delete(*doomed)


@pytest.fixture
async def ta_env(
    base_database_url: str,
    template_database: str,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[TaEnv]:
    name = f"campus_test_{uuid4().hex[:12]}"
    await _admin(base_database_url, f'CREATE DATABASE "{name}" TEMPLATE "{template_database}"')
    url = _with_database(base_database_url, name)

    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "ok")
    monkeypatch.setenv("AI_USER_RPM", "1000")
    monkeypatch.setenv("AI_USER_DAILY_LIMIT", "30")
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "")
    monkeypatch.delenv("EMBED_DIM", raising=False)
    get_settings.cache_clear()
    await dispose_engine()
    await close_redis()

    day = date(2200, 1, 1) + timedelta(days=secrets.randbelow(300 * 365))
    monkeypatch.setattr(quota, "today", lambda: day)
    user_floor = 1_000_000 + secrets.randbelow(10**12)

    async with get_session_factory()() as session:
        await session.execute(text(f"ALTER TABLE users ALTER COLUMN id RESTART WITH {user_floor}"))
        seeded = await seed_content(session)
        await session.commit()

    transport = httpx.ASGITransport(app=app)
    client = httpx.AsyncClient(transport=transport, base_url="http://ai.test")
    env = TaEnv(client=client, day=day, seeded=seeded, guest_tokens=[])
    try:
        yield env
    finally:
        await client.aclose()
        try:
            await _delete_test_keys(day, user_floor)
            if env.guest_tokens:
                await get_redis().delete(*(f"guest:{t}" for t in env.guest_tokens))
        finally:
            await close_redis()
            await dispose_engine()
            get_settings.cache_clear()
            await _admin(base_database_url, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')

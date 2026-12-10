"""Core 테스트 공용 픽스처.

DB 가 필요한 테스트는 `db_client` 를 쓴다:
- 테스트 세션당 임시 DB(campus_test_*) 하나를 만들고 Alembic head 로 올린다 (끝나면 DROP).
- 테스트마다 앱의 get_session 을 그 DB 로 바꾸고, 끝나면 모든 테이블을 비운다.
"""

import asyncio
import os
import random
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from uuid import uuid4

import asyncpg
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests._fixtures import DbClient

from app.main import app
from campus_common import create_engine, get_session, get_settings
from campus_common.models import Base
from campus_common.redis import STREAM_EVENTS_ATTEMPT, close_redis, get_redis

COMMON_DIR = Path(__file__).resolve().parents[3] / "packages" / "common"


def _asyncpg_dsn(sqlalchemy_url: str, database: str) -> str:
    url = make_url(sqlalchemy_url).set(drivername="postgresql", database=database)
    return url.render_as_string(hide_password=False)


async def _admin_execute(base_url: str, sql: str) -> None:
    conn = await asyncpg.connect(_asyncpg_dsn(base_url, "postgres"))
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


@pytest.fixture(scope="session")
def migrated_database_url() -> Iterator[str]:
    base_url = os.environ.get("DATABASE_URL")
    if not base_url:
        configured = get_settings().database_url  # SecretStr | None (.env 로만 읽는 로컬)
        base_url = configured.get_secret_value() if configured is not None else None
    if not base_url:
        raise RuntimeError("DATABASE_URL must be set to run DB tests")
    db_name = f"campus_test_{uuid4().hex[:12]}"
    asyncio.run(_admin_execute(base_url, f'CREATE DATABASE "{db_name}"'))
    url = make_url(base_url).set(database=db_name).render_as_string(hide_password=False)
    try:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=COMMON_DIR,
            env={**os.environ, "DATABASE_URL": url},
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        yield url
    finally:
        asyncio.run(_admin_execute(base_url, f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))


@pytest.fixture
async def db_client(migrated_database_url: str) -> AsyncIterator[DbClient]:
    engine = create_engine(migrated_database_url)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = _override_session
    ip = f"10.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(1, 254)}"
    transport = httpx.ASGITransport(app=app, client=(ip, 50000))
    # 테스트가 개발용 Redis 의 events:attempt 에 넣은 항목만 끝나고 지운다 (Worker 가 소비하지 않게)
    last = await get_redis().xrevrange(STREAM_EVENTS_ATTEMPT, count=1)
    events_after = f"({last[0][0]}" if last else "-"
    try:
        async with (
            httpx.AsyncClient(transport=transport, base_url="http://test") as client,
            factory() as seed_session,
        ):
            yield DbClient(client=client, session=seed_session, ip=ip)
    finally:
        app.dependency_overrides.pop(get_session, None)
        tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
        async with engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        await engine.dispose()
        try:
            redis = get_redis()
            keys = [k async for k in redis.scan_iter(match=f"rl:*:{ip}")]
            if keys:
                await redis.delete(*keys)
            added = await redis.xrange(STREAM_EVENTS_ATTEMPT, min=events_after)
            if added:
                await redis.xdel(STREAM_EVENTS_ATTEMPT, *(entry_id for entry_id, _ in added))
        finally:
            await close_redis()  # 클라이언트가 테스트 이벤트 루프에 묶이지 않게

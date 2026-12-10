import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy.engine import make_url

from campus_common.config import get_settings

COMMON_DIR = Path(__file__).resolve().parents[1]


def _get_base_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        configured = get_settings().database_url
        url = configured.get_secret_value() if configured is not None else None
    if not url:
        raise RuntimeError("DATABASE_URL must be set to run DB tests")
    return url


def _to_asyncpg_dsn(sqlalchemy_url: str, *, database: str | None = None) -> str:
    parsed = make_url(sqlalchemy_url)
    if database is not None:
        parsed = parsed.set(database=database)
    return parsed.set(drivername="postgresql").render_as_string(hide_password=False)


def _with_database(sqlalchemy_url: str, database: str) -> str:
    return make_url(sqlalchemy_url).set(database=database).render_as_string(hide_password=False)


def run_alembic(database_url: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "DATABASE_URL": database_url}
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=COMMON_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
async def temp_database_url() -> AsyncIterator[str]:
    """Create a temporary campus_test_* database on the configured Postgres server and drop it."""
    base_url = _get_base_database_url()
    db_name = f"campus_test_{uuid4().hex[:12]}"
    admin_dsn = _to_asyncpg_dsn(base_url, database="postgres")

    conn = await asyncpg.connect(admin_dsn)
    try:
        await conn.execute(f'CREATE DATABASE "{db_name}"')
    finally:
        await conn.close()

    temp_url = _with_database(base_url, db_name)
    try:
        yield temp_url
    finally:
        drop_conn = await asyncpg.connect(admin_dsn)
        try:
            await drop_conn.execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')
        finally:
            await drop_conn.close()

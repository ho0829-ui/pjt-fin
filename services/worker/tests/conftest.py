"""Worker test fixtures.

DB tests run against throwaway `campus_test_*` databases on the configured Postgres
server: one migrated template per session, cloned per test (`CREATE DATABASE … TEMPLATE`).
The global DATABASE_URL is swapped (then `get_settings.cache_clear()` → `dispose_engine()`)
so code that calls `get_engine()` / `get_session_factory()` directly uses the test DB.

Redis tests use a DB reserved for tests (`WORKER_TEST_REDIS_DB`, else 10 + WORKTREE_SLOT % 6,
the same rule as core and realtime), never the dev DB: the worker writes fixed keys such as
`content:sync:last` that the dev server reads.
"""

import asyncio
import os
import shutil
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy.engine import make_url

from campus_common.config import get_settings
from campus_common.db import dispose_engine

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parents[2]
COMMON_DIR = REPO_ROOT / "packages" / "common"
FIXTURE_CONTENT = TESTS_DIR / "fixtures" / "content"
SCHEMA_DIR = REPO_ROOT / "docs" / "openapi" / "schemas" / "experiment-types"
REDIS_TEST_DB_BASE = 10


def worker_test_redis_url() -> str:
    base = os.environ.get("REDIS_URL") or get_settings().redis_url.get_secret_value()
    override = os.environ.get("WORKER_TEST_REDIS_DB")
    db = int(override) if override else REDIS_TEST_DB_BASE + get_settings().worktree_slot % 6
    parts = urlsplit(base)
    current = parts.path.strip("/")
    if current.isdigit() and int(current) == db:
        raise RuntimeError(f"test Redis DB {db} would be the dev DB; set WORKER_TEST_REDIS_DB")
    return urlunsplit((parts.scheme, parts.netloc, f"/{db}", "", ""))


@pytest.fixture(scope="session")
def redis_url() -> str:
    """The test Redis DB (see the module docstring)."""
    return worker_test_redis_url()


def _base_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        configured = get_settings().database_url
        url = configured.get_secret_value() if configured is not None else None
    if not url:
        raise RuntimeError("DATABASE_URL must be set (env or .env) to run DB tests")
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
    name = f"campus_test_tpl_{uuid4().hex[:10]}"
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


@pytest.fixture
async def db_url(base_database_url: str, template_database: str) -> AsyncIterator[str]:
    name = f"campus_test_{uuid4().hex[:12]}"
    await _admin(base_database_url, f'CREATE DATABASE "{name}" TEMPLATE "{template_database}"')
    url = _with_database(base_database_url, name)
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    get_settings.cache_clear()
    await dispose_engine()
    try:
        yield url
    finally:
        await dispose_engine()
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()
        await _admin(base_database_url, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def content_root(tmp_path: Path) -> Path:
    """A writable copy of tests/fixtures/content."""
    dest = tmp_path / "content"
    shutil.copytree(FIXTURE_CONTENT, dest)
    return dest

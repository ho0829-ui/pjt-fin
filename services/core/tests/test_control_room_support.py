"""Shared helpers for the library / control room / content admin tests (no tests here).

- Redis: a test DB, never this worktree's dev DB (``CORE_TEST_REDIS_DB`` or
  10 + ``WORKTREE_SLOT`` % 6, the F-AUTH convention). Only the key families these domains
  use are deleted before and after each test — no FLUSHDB.
- DB: ``db_client`` from conftest (temporary ``campus_test_*`` database).
- Secrets (JWT, internal token) are generated per run (gitleaks).
- The response cache's 10-second stats bucket is frozen for the test (``CtrlEnv.bucket``):
  counters written by a request and read by an assertion land in the same bucket even when
  the wall clock crosses a 10-second boundary in between.
"""

from __future__ import annotations

import json
import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse, urlsplit, urlunsplit

import httpx
import jsonschema
import jwt
import pytest
import yaml
from redis.asyncio import Redis
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from sqlalchemy.ext.asyncio import AsyncSession
from tests._fixtures import DbClient

from app import response_cache
from app.repositories import control_room as control_room_repo
from campus_common import get_settings
from campus_common.models import User
from campus_common.redis import close_redis, get_redis

API = "/api/v1"
TEST_JWT_SECRET = secrets.token_urlsafe(32)
REDIS_TEST_DB_BASE = 10
KEY_PATTERNS = (
    "cache:*",
    "control:*",
    "content:sync:last",
    "rl:library_search:*",
    "presence:*",
    "gb:*",
    "events:*",
    "dlq:events:*",
    "ai:budget:*",
)
OPENAPI_DIR = Path(__file__).resolve().parents[3] / "docs" / "openapi"
CORE_YAML_URI = (OPENAPI_DIR / "core.yaml").as_uri()


def core_test_redis_url() -> str:
    base = os.environ.get("REDIS_URL") or get_settings().redis_url.get_secret_value()
    override = os.environ.get("CORE_TEST_REDIS_DB")
    db = int(override) if override else REDIS_TEST_DB_BASE + get_settings().worktree_slot % 6
    parts = urlsplit(base)
    current = parts.path.strip("/")
    if current.isdigit() and int(current) == db:
        raise RuntimeError(f"test Redis DB {db} would be the dev DB; set CORE_TEST_REDIS_DB")
    return urlunsplit((parts.scheme, parts.netloc, f"/{db}", "", ""))


async def clear_keys(redis: Redis) -> None:
    for pattern in KEY_PATTERNS:
        doomed = [key async for key in redis.scan_iter(match=pattern, count=500)]
        if doomed:
            await redis.delete(*doomed)


@dataclass
class CtrlEnv:
    client: httpx.AsyncClient
    session: AsyncSession
    internal_token: str
    bucket: int  # the frozen stats bucket (see the module docstring)

    @property
    def redis(self) -> Redis:
        return get_redis()


@asynccontextmanager
async def ctrl_env(
    db_client: DbClient, monkeypatch: pytest.MonkeyPatch, **env: str
) -> AsyncIterator[CtrlEnv]:
    redis_url = core_test_redis_url()
    internal_token = secrets.token_urlsafe(24)
    await close_redis()
    values = {
        "REDIS_URL": redis_url,
        "JWT_SECRET": TEST_JWT_SECRET,
        "TRUSTED_PROXY_HOPS": "1",
        "INTERNAL_API_TOKEN": internal_token,
        "CONTROL_ROOM_DEMO": "0",
        "LIBRARY_SEARCH_RATE_LIMIT_PER_MIN": "30",
        "LLM_MODE": "mock",
        "AI_DAILY_BUDGET_TOKENS": "",
        **env,
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    bucket = response_cache.stats_bucket()

    def frozen_bucket(now: float | None = None) -> int:
        return bucket

    # Both the middleware (writes) and the metrics read look the function up at call time.
    monkeypatch.setattr(response_cache, "stats_bucket", frozen_bucket)
    monkeypatch.setattr(control_room_repo, "stats_bucket", frozen_bucket)
    await clear_keys(get_redis())
    db_client.client.headers["X-Forwarded-For"] = (
        f"10.{secrets.randbelow(250)}.{secrets.randbelow(250)}.{secrets.randbelow(250) + 1}"
    )
    try:
        yield CtrlEnv(
            client=db_client.client,
            session=db_client.session,
            internal_token=internal_token,
            bucket=bucket,
        )
    finally:
        try:
            await close_redis()
            monkeypatch.setenv("REDIS_URL", redis_url)
            get_settings.cache_clear()
            await clear_keys(get_redis())
        finally:
            await close_redis()
            get_settings.cache_clear()


def access_token(user_id: int, *, ttl: timedelta = timedelta(minutes=15)) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + ttl, "type": "access"},
        TEST_JWT_SECRET,
        algorithm="HS256",
    )


async def add_user(session: AsyncSession, *, role: str = "researcher") -> str:
    """A user row and its access token."""
    user = User(nickname=f"u{secrets.randbelow(10**6)}", role=role)
    session.add(user)
    await session.commit()
    return access_token(user.id)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _retrieve(uri: str) -> Resource:
    path = Path(unquote(urlparse(uri).path))
    raw = path.read_text(encoding="utf-8")
    contents = json.loads(raw) if path.suffix == ".json" else yaml.safe_load(raw)
    return Resource.from_contents(contents, default_specification=DRAFT202012)


def assert_matches_openapi(body: Any, schema_name: str) -> None:
    """The body must pass ``docs/openapi/core.yaml`` ``components.schemas[schema_name]``."""
    jsonschema.Draft202012Validator(
        {"$ref": f"{CORE_YAML_URI}#/components/schemas/{schema_name}"},
        registry=Registry(retrieve=_retrieve),  # type: ignore[call-arg]
        format_checker=jsonschema.FormatChecker(),
    ).validate(body)

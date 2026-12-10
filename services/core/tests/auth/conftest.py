"""F-AUTH fixtures (kept in tests/auth/ so they never collide with tests/conftest.py).

- one temporary ``campus_test_auth_*`` database per session (alembic head, dropped at the end)
- env set with monkeypatch: CI (ENV=test) and local (.env) behave the same
- the global engine / Redis client are switched (DATABASE_URL, REDIS_URL + cache_clear +
  dispose), so background tasks using get_session_factory()/get_redis() hit the test stores too
- Redis: a dedicated test DB (10 + WORKTREE_SLOT % 6, or CORE_TEST_REDIS_DB), FLUSHDB per test
- every test gets its own client IP via X-Forwarded-For (TRUSTED_PROXY_HOPS=1)
- mail goes to an in-memory sender; Google is an httpx.MockTransport fake server
"""

import asyncio
import base64
import hashlib
import os
import secrets
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit, urlunsplit
from uuid import uuid4

import asyncpg
import httpx
import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy.engine import make_url

from app.mail import MailMessage, get_mail_sender
from app.routers import me as me_router
from app.routers.auth import build_router
from app.security.google_oauth import (
    GOOGLE_AUTHORIZE_URL,
    GOOGLE_TOKEN_URL,
    GOOGLE_USERINFO_URL,
    get_google_client_factory,
    make_google_client_factory,
)
from campus_common import create_app, dispose_engine, get_settings
from campus_common.redis import close_redis, get_redis

REPO_ROOT = Path(__file__).resolve().parents[4]
COMMON_DIR = REPO_ROOT / "packages" / "common"

WEB_ORIGIN = "http://web.test"
API = "/api/v1"
TEST_JWT_SECRET = "f-auth-test-secret-0123456789abcdef"
TEST_INTERNAL_TOKEN = "f-auth-internal-token"
GOOGLE_CLIENT_ID = "fake-google-client-id"
GOOGLE_CLIENT_SECRET = "fake-google-client-secret"
STRONG_PASSWORD = "campus2026!"
ORIGIN = {"Origin": WEB_ORIGIN}

REDIS_TEST_DB_BASE = 10


def base_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        configured = get_settings().database_url
        url = configured.get_secret_value() if configured is not None else None
    if not url:
        raise RuntimeError("DATABASE_URL must be set to run F-AUTH DB tests")
    return url


def _asyncpg_dsn(url: str, database: str) -> str:
    return (
        make_url(url)
        .set(drivername="postgresql", database=database)
        .render_as_string(hide_password=False)
    )


async def _admin_execute(dsn: str, sql: str) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


@pytest.fixture(scope="session")
def auth_database_url(dev_database_url: str) -> Iterator[str]:
    base = dev_database_url
    name = f"campus_test_auth_{uuid4().hex[:10]}"
    admin_dsn = _asyncpg_dsn(base, "postgres")
    asyncio.run(_admin_execute(admin_dsn, f'CREATE DATABASE "{name}"'))
    url = make_url(base).set(database=name).render_as_string(hide_password=False)
    try:
        migrated = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=COMMON_DIR,
            env={**os.environ, "DATABASE_URL": url},
            capture_output=True,
            text=True,
            check=False,
        )
        assert migrated.returncode == 0, migrated.stderr
        yield url
    finally:
        asyncio.run(_admin_execute(admin_dsn, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


def base_redis_url() -> str:
    return os.environ.get("REDIS_URL") or get_settings().redis_url.get_secret_value()


def _redis_db_of(url: str) -> int:
    path = urlsplit(url).path.strip("/")
    return int(path) if path.isdigit() else 0


@pytest.fixture(scope="session")
def dev_redis_url() -> str:
    """REDIS_URL before any test patched it (this worktree's dev DB, or CI's)."""
    return base_redis_url()


@pytest.fixture(scope="session")
def dev_database_url() -> str:
    """DATABASE_URL before any test patched it (this worktree's dev DB, or CI's)."""
    return base_database_url()


@pytest.fixture(scope="session")
def auth_redis_url(dev_redis_url: str) -> str:
    """A Redis DB reserved for tests (never the dev DB of this worktree)."""
    base = dev_redis_url
    override = os.environ.get("CORE_TEST_REDIS_DB")
    db = int(override) if override else REDIS_TEST_DB_BASE + get_settings().worktree_slot % 6
    if db == _redis_db_of(base):
        raise RuntimeError(f"test Redis DB {db} would be the dev DB; set CORE_TEST_REDIS_DB")
    parts = urlsplit(base)
    return urlunsplit((parts.scheme, parts.netloc, f"/{db}", "", ""))


@pytest.fixture
async def auth_env(
    auth_database_url: str,
    auth_redis_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[None]:
    await dispose_engine()
    await close_redis()
    env = {
        "DATABASE_URL": auth_database_url,
        "REDIS_URL": auth_redis_url,
        "JWT_SECRET": TEST_JWT_SECRET,
        "JWT_ACCESS_TTL_MIN": "15",
        "JWT_REFRESH_TTL_DAYS": "14",
        "DOMAIN": WEB_ORIGIN,
        "TRUSTED_PROXY_HOPS": "1",
        "GUEST_RATE_LIMIT_PER_MIN": "60",
        "INTERNAL_API_TOKEN": TEST_INTERNAL_TOKEN,
        "GOOGLE_CLIENT_ID": GOOGLE_CLIENT_ID,
        "GOOGLE_CLIENT_SECRET": GOOGLE_CLIENT_SECRET,
        "GOOGLE_REDIRECT_URI": f"{WEB_ORIGIN}{API}/auth/google/callback",
        "MAIL_BACKEND": "smtp",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    await get_redis().flushdb()
    try:
        yield
    finally:
        await get_redis().flushdb()
        await dispose_engine()
        await close_redis()
        get_settings.cache_clear()


class MemoryMailer:
    def __init__(self) -> None:
        self.sent: list[MailMessage] = []

    async def send(self, message: MailMessage) -> None:
        self.sent.append(message)

    def last_token(self) -> str:
        assert self.sent, "no mail was sent"
        link = next(line for line in self.sent[-1].text.splitlines() if line.startswith(WEB_ORIGIN))
        fragment = urlsplit(link).fragment
        assert fragment.startswith("token=")
        return fragment.removeprefix("token=")


@dataclass
class FakeGoogle:
    """In-process fake of Google's authorize / token / userinfo endpoints (httpx2 transport,
    the HTTP client Authlib uses)."""

    profile: dict[str, Any] = field(
        default_factory=lambda: {
            "sub": f"google-{uuid4().hex[:12]}",
            "email": f"g-{uuid4().hex[:8]}@gmail.test",
            "email_verified": True,
            "name": "Google 연구원",
        }
    )
    codes: dict[str, dict[str, Any]] = field(default_factory=dict)
    access_tokens: dict[str, dict[str, Any]] = field(default_factory=dict)
    token_calls: int = 0

    def authorize(self, authorization_url: str) -> tuple[str, str]:
        """Act as the user approving consent: return ``(code, state)``."""
        parts = urlsplit(authorization_url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == GOOGLE_AUTHORIZE_URL
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        assert query["response_type"] == "code"
        assert query["client_id"] == GOOGLE_CLIENT_ID
        assert query["code_challenge_method"] == "S256"
        assert "openid" in query["scope"].split()
        code = secrets.token_urlsafe(16)
        self.codes[code] = {
            "challenge": query["code_challenge"],
            "redirect_uri": query["redirect_uri"],
            "profile": dict(self.profile),
        }
        return code, query["state"]

    def _token(self, request: httpx2.Request) -> httpx2.Response:
        self.token_calls += 1
        form = {key: values[0] for key, values in parse_qs(request.content.decode()).items()}
        expected_basic = base64.b64encode(
            f"{GOOGLE_CLIENT_ID}:{GOOGLE_CLIENT_SECRET}".encode()
        ).decode()
        if request.headers.get("authorization") != f"Basic {expected_basic}":
            return httpx2.Response(401, json={"error": "invalid_client"})
        grant = self.codes.pop(form.get("code", ""), None)
        if grant is None or form.get("grant_type") != "authorization_code":
            return httpx2.Response(400, json={"error": "invalid_grant"})
        verifier = form.get("code_verifier", "")
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        if challenge != grant["challenge"] or form.get("redirect_uri") != grant["redirect_uri"]:
            return httpx2.Response(400, json={"error": "invalid_grant"})
        access = secrets.token_urlsafe(16)
        self.access_tokens[access] = grant["profile"]
        return httpx2.Response(
            200,
            json={"access_token": access, "token_type": "Bearer", "expires_in": 3599},
        )

    def _userinfo(self, request: httpx2.Request) -> httpx2.Response:
        auth = request.headers.get("authorization", "")
        profile = self.access_tokens.get(auth.removeprefix("Bearer "))
        if profile is None:
            return httpx2.Response(401, json={"error": "invalid_token"})
        return httpx2.Response(200, json=profile)

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        url = str(request.url.copy_with(query=None))
        if request.method == "POST" and url == GOOGLE_TOKEN_URL:
            return self._token(request)
        if request.method == "GET" and url == GOOGLE_USERINFO_URL:
            return self._userinfo(request)
        return httpx2.Response(404, json={"error": "not_found"})


@pytest.fixture
def mailer() -> MemoryMailer:
    return MemoryMailer()


@pytest.fixture
def fake_google() -> FakeGoogle:
    return FakeGoogle()


def build_test_app(env: str, mailer: MemoryMailer, fake_google: FakeGoogle) -> FastAPI:
    app = create_app("core-auth-test", health_path=f"{API}/health")
    app.include_router(build_router(env), prefix=API)
    app.include_router(me_router.router, prefix=API)
    app.dependency_overrides[get_mail_sender] = lambda: mailer
    google_factory = make_google_client_factory(transport=httpx2.MockTransport(fake_google.handler))
    app.dependency_overrides[get_google_client_factory] = lambda: google_factory
    return app


def random_client_ip() -> str:
    return f"10.{secrets.randbelow(250)}.{secrets.randbelow(250)}.{secrets.randbelow(250) + 1}"


def make_client(app: FastAPI, *, client_ip: str | None = None) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(
        transport=transport,
        base_url=WEB_ORIGIN,
        headers={"X-Forwarded-For": client_ip or random_client_ip()},
    )


@pytest.fixture
async def auth_app(auth_env: None, mailer: MemoryMailer, fake_google: FakeGoogle) -> FastAPI:
    return build_test_app("test", mailer, fake_google)


@pytest.fixture
async def client(auth_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with make_client(auth_app) as http:
        yield http


async def signup_user(
    client: httpx.AsyncClient,
    *,
    email: str | None = None,
    password: str = STRONG_PASSWORD,
    nickname: str = "새연구원",
) -> dict[str, Any]:
    response = await client.post(
        f"{API}/auth/signup",
        json={
            "email": email or f"user-{uuid4().hex[:10]}@example.com",
            "password": password,
            "nickname": nickname,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def bearer(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def use_refresh_cookie(client: httpx.AsyncClient, token: str | None) -> None:
    """Replace the client's refresh cookie (as a browser holding that token would send)."""
    client.cookies.clear()
    if token is not None:
        client.cookies.set("refresh_token", token, domain="web.test", path="/api/v1/auth")

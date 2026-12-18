"""Shared pytest fixtures for ai-proxy tests (Redis prefix isolation, no FLUSHDB)."""

from __future__ import annotations

import os
import secrets
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

# N5: never read the developer's root .env (live GMS settings) and drop any LLM_*/EMBED_*
# already exported in the shell, before app.config is imported.
os.environ["ENV"] = "test"
_LIVE_ENV_PREFIXES = ("LLM_", "EMBED_")
for _name in [n for n in os.environ if n.startswith(_LIVE_ENV_PREFIXES)]:
    os.environ.pop(_name, None)

from app.config import reset_settings_cache  # noqa: E402
from app.llm import close_shared_clients, reset_upstream_compat  # noqa: E402
from app.main import app  # noqa: E402
from app.redis_store import close_async_redis, delete_by_prefix, get_async_redis  # noqa: E402

_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


def _read_worktree_redis_url() -> tuple[str, str]:
    slot = os.environ.get("WORKTREE_SLOT", "0").strip() or "0"
    redis_url = os.environ.get("REDIS_URL", "").strip()
    if not redis_url and _ENV_PATH.exists():
        for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
            if line.startswith("REDIS_URL="):
                redis_url = line.split("=", 1)[1].strip()
            elif line.startswith("WORKTREE_SLOT="):
                slot = line.split("=", 1)[1].strip() or slot
    return redis_url or "redis://localhost:6379/0", slot


@pytest.fixture(autouse=True)
def _no_live_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts without live GMS settings; tests set fake values explicitly (N5)."""
    for name in [n for n in os.environ if n.startswith(_LIVE_ENV_PREFIXES)]:
        monkeypatch.delenv(name, raising=False)


@pytest_asyncio.fixture(autouse=True)
async def _close_shared_upstream_clients() -> AsyncIterator[None]:
    yield
    await close_shared_clients()


@pytest.fixture(autouse=True)
def _reset_upstream_compat() -> Iterator[None]:
    """Process-wide upstream capability flags (reasoning_effort/stream_options) start fresh."""
    reset_upstream_compat()
    yield
    reset_upstream_compat()


@pytest_asyncio.fixture
async def proxy_env(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[dict[str, str]]:
    """Isolated test env with per-test Redis key prefix and fresh random internal token."""
    redis_url, slot = _read_worktree_redis_url()
    # Guard against accidental DB 0 usage when running locally on a worktree
    parsed_db = (urlsplit(redis_url).path.lstrip("/") or "0").split("/")[0]
    prefix = f"test:{slot}:aiproxy-{secrets.token_hex(4)}:"
    token = secrets.token_urlsafe(24)

    monkeypatch.setenv("ENV", "dev")
    monkeypatch.setenv("REDIS_URL", redis_url)
    monkeypatch.setenv("REDIS_KEY_PREFIX", prefix)
    monkeypatch.setenv("INTERNAL_API_TOKEN", token)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "ok")
    monkeypatch.setenv("EMBED_DIM", "1536")
    monkeypatch.delenv("AI_DAILY_BUDGET_TOKENS", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("EMBED_MODEL", raising=False)
    monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
    monkeypatch.delenv("LLM_REASONING_HEADROOM_TOKENS", raising=False)
    reset_settings_cache()

    try:
        yield {"token": token, "prefix": prefix, "redis_url": redis_url, "redis_db": parsed_db}
    finally:
        reset_settings_cache()
        client = get_async_redis()
        await delete_by_prefix(prefix, client=client)
        await close_async_redis()


@pytest_asyncio.fixture
async def api_client(proxy_env: dict[str, str]) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client

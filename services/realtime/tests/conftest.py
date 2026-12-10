"""Realtime test fixtures.

- Real uvicorn servers on ephemeral ports inside the test's event loop, real ``websockets``
  clients: handshake status, Origin, X-Forwarded-For and close codes go over the wire.
- Redis: a DB reserved for tests (``RT_TEST_REDIS_DB``, else 10 + WORKTREE_SLOT % 6, the
  same rule as core's ``auth_redis_url``), never the dev DB; FLUSHDB only on that DB.
- Every app gets its own Redis client, so two servers (two instance ids) share one test DB.
- Building slugs come from a static loader unless a test asks for the DB loader.
"""

import asyncio
import contextlib
import json
import os
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import pytest
import uvicorn
from fastapi import FastAPI
from redis.asyncio import Redis
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from app.runtime import Runtime, build_app
from app.settings import RealtimeConfig
from campus_common import get_settings

ORIGIN = "http://web.test"
CAMPUS = "/rt/v1/campus"
SLUGS = frozenset({"os", "network", "db", "ds", "hall"})
REDIS_TEST_DB_BASE = 10


def _redis_db_of(url: str) -> int:
    path = urlsplit(url).path.strip("/")
    return int(path) if path.isdigit() else 0


@pytest.fixture(scope="session")
def rt_redis_url() -> str:
    """A Redis DB reserved for tests (never the dev DB of this worktree)."""
    base = os.environ.get("REDIS_URL") or get_settings().redis_url.get_secret_value()
    override = os.environ.get("RT_TEST_REDIS_DB")
    db = int(override) if override else REDIS_TEST_DB_BASE + get_settings().worktree_slot % 6
    if db == _redis_db_of(base):
        raise RuntimeError(f"test Redis DB {db} would be the dev DB; set RT_TEST_REDIS_DB")
    parts = urlsplit(base)
    return urlunsplit((parts.scheme, parts.netloc, f"/{db}", "", ""))


@pytest.fixture
async def redis(rt_redis_url: str) -> AsyncIterator[Redis]:
    client = Redis.from_url(rt_redis_url, decode_responses=True)
    await client.flushdb()
    try:
        yield client
    finally:
        await client.flushdb()
        await client.aclose()


@pytest.fixture
def trusted_hops(monkeypatch: pytest.MonkeyPatch) -> Iterable[None]:
    """Client IP from X-Forwarded-For (one trusted proxy), so each test picks its own IPs."""
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "1")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def fast_config(**overrides: Any) -> RealtimeConfig:
    base = RealtimeConfig(
        allowed_origin=ORIGIN,
        tick_sec=0.1,
        presence_window_ms=1000,
        idle_timeout_sec=5.0,
        close_timeout_sec=1.0,
        drain_spread_sec=0.2,
        drain_timeout_sec=2.0,
    )
    return replace(base, **overrides)


def static_slugs(slugs: Iterable[str] = SLUGS) -> Callable[[], Awaitable[list[str]]]:
    async def load() -> list[str]:
        return list(slugs)

    return load


class _NoSignalServer(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):  # type: ignore[override]
        yield  # leave pytest's signal handlers alone


@dataclass
class RunningServer:
    app: FastAPI
    server: uvicorn.Server
    task: asyncio.Task[None]
    port: int

    @property
    def runtime(self) -> Runtime:
        return self.app.state.rt

    def url(self, path: str = CAMPUS) -> str:
        return f"ws://127.0.0.1:{self.port}{path}"

    async def stop(self) -> None:
        if self.task.done():
            return
        self.server.should_exit = True
        async with asyncio.timeout(10):
            await self.task


@contextlib.asynccontextmanager
async def run_server(
    redis_url: str,
    *,
    config: RealtimeConfig | None = None,
    instance_id: str | None = None,
    slug_loader: Callable[[], Awaitable[Iterable[str]]] | None = None,
    database_url: str | None = None,
) -> AsyncIterator[RunningServer]:
    app = build_app(
        config=config or fast_config(),
        redis_url=redis_url,
        database_url=database_url,
        slug_loader=slug_loader if slug_loader is not None or database_url else static_slugs(),
        instance_id=instance_id,
        handle_sigterm=False,
    )
    server = _NoSignalServer(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=0,
            lifespan="on",
            log_config=None,
            ws_max_size=4096,  # same as the Dockerfile
        )
    )
    task = asyncio.create_task(server.serve())
    async with asyncio.timeout(10):
        while not server.started:
            if task.done():
                task.result()
                raise RuntimeError("server stopped during startup")
            await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    running = RunningServer(app=app, server=server, task=task, port=port)
    try:
        yield running
    finally:
        await running.stop()


@pytest.fixture
def server_factory(
    redis: Redis, rt_redis_url: str
) -> Callable[..., contextlib.AbstractAsyncContextManager[RunningServer]]:
    def factory(**kwargs: Any) -> contextlib.AbstractAsyncContextManager[RunningServer]:
        return run_server(rt_redis_url, **kwargs)

    return factory


async def ws_connect(
    url: str, *, origin: str | None = ORIGIN, ip: str | None = None
) -> ClientConnection:
    """Test client. ``max_queue=None``: a test that reads only some presence messages must not
    hit websockets' read backpressure (16 unread frames), which would stall its own close()."""
    headers = {"X-Forwarded-For": ip} if ip else {}
    return await connect(
        url,
        origin=origin,  # type: ignore[arg-type]
        additional_headers=headers,
        open_timeout=5,
        max_queue=None,
    )


async def send_json(ws: ClientConnection, payload: dict[str, Any]) -> None:
    await ws.send(json.dumps(payload))


async def wait_presence(
    ws: ClientConnection,
    predicate: Callable[[dict[str, Any]], bool],
    timeout: float = 3.0,
) -> dict[str, Any]:
    """Read messages until a ``presence`` matches ``predicate``."""
    last: dict[str, Any] | None = None
    try:
        async with asyncio.timeout(timeout):
            while True:
                message = json.loads(await ws.recv())
                assert message["type"] == "presence"
                last = message
                if predicate(message):
                    return message
    except TimeoutError:
        raise AssertionError(f"no matching presence within {timeout}s (last: {last})") from None


async def expect_close(ws: ClientConnection, timeout: float = 3.0) -> tuple[int, str]:
    """Read until the server closes; returns the (code, reason) it sent."""
    async with asyncio.timeout(timeout):
        try:
            while True:
                await ws.recv()
        except ConnectionClosed as exc:
            assert exc.rcvd is not None, "connection dropped without a close frame"
            return exc.rcvd.code, exc.rcvd.reason

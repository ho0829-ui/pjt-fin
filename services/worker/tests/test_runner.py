"""Worker loop (`python -m app`): consume → sync → reconcile, failures, graceful SIGTERM."""

import asyncio
import os
import signal
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import pytest
from redis.asyncio import Redis
from tests.content_helpers import fetch, sync
from tests.fake_embedder import FakeEmbedder

from app.ai_client import AiServiceError
from app.content.consumer import CONTENT_GROUP, ContentEvent
from app.content.embed import EmbedReport, run_reconcile
from app.content.sync import SyncReport
from app.runner import RECONCILE_BACKOFF_START_SEC, ReconcileSchedule, run_loop
from campus_common.config import get_settings
from campus_common.redis import dlq_stream

WORKER_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture
async def redis() -> AsyncIterator[Redis]:
    client = Redis.from_url(get_settings().redis_url.get_secret_value(), decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture
async def stream(redis: Redis) -> AsyncIterator[str]:
    name = f"test:events:content:{uuid4().hex[:12]}"
    yield name
    await redis.delete(name, dlq_stream(name))


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0
        self.step = 0.0  # seconds added on every read (time passes between loop turns)

    def __call__(self) -> float:
        self.now += self.step
        return self.now


async def _pending(redis: Redis, stream: str) -> int:
    return int((await redis.xpending(stream, CONTENT_GROUP))["pending"])


def test_schedule_backoff_and_interval() -> None:
    schedule = ReconcileSchedule(next_at=0)
    assert schedule.failed(100) == RECONCILE_BACKOFF_START_SEC
    assert schedule.failed(100) == RECONCILE_BACKOFF_START_SEC * 2
    for _ in range(10):
        schedule.failed(100)
    assert schedule.next_at == 100 + 600  # capped at 10 minutes
    schedule.succeeded(100)
    assert schedule.failures == 0 and schedule.next_at == 100 + 30 * 60
    schedule.request_now(150)
    assert schedule.next_at == 150


async def test_loop_processes_one_message_then_reconciles_and_stops(
    db_url: str, content_root: Path, redis: Redis, stream: str
) -> None:
    stop = asyncio.Event()
    embedder = FakeEmbedder()
    reconciles: list[EmbedReport] = []

    async def handler(event: ContentEvent) -> SyncReport:
        return await sync(content_root, only=event.only, force=event.force)

    async def reconcile(stop_event: asyncio.Event) -> EmbedReport:
        report = await run_reconcile(embedder, stop=stop_event)
        reconciles.append(report)
        if len(reconciles) == 2:  # start-up + after the committed sync
            stop.set()
        return report

    await redis.xadd(stream, {"type": "sync", "ref": "abc123", "requested_by": "ci"})
    stats = await asyncio.wait_for(
        run_loop(
            redis,
            "w1",
            stop=stop,
            handler=handler,
            reconcile=reconcile,
            stream=stream,
            block_ms=200,
        ),
        timeout=30,
    )
    assert (stats.messages, stats.syncs_committed, stats.reconciles) == (1, 1, 2)
    assert reconciles[0].published == 0 and reconciles[1].created == 5
    assert await _pending(redis, stream) == 0
    assert len(await fetch("SELECT 1 FROM rag_chunks")) == 5


async def test_reconcile_failure_acks_message_and_backoff_recovers(
    db_url: str, content_root: Path, redis: Redis, stream: str
) -> None:
    stop = asyncio.Event()
    clock = FakeClock()
    embedder = FakeEmbedder()
    embedder.fail = AiServiceError("AI 서비스 연결 실패 (ConnectError)")
    calls: list[str] = []

    async def handler(event: ContentEvent) -> SyncReport:
        return await sync(content_root)

    async def reconcile(stop_event: asyncio.Event) -> EmbedReport:
        try:
            report = await run_reconcile(embedder, stop=stop_event)
        except AiServiceError:
            calls.append("failed")
            if calls.count("failed") == 2:  # start-up + post-sync both failed
                embedder.fail = None  # the AI comes back …
                clock.step = RECONCILE_BACKOFF_START_SEC * 2 + 1  # … and the backoff elapses
            raise
        calls.append(report.status)
        stop.set()
        return report

    await redis.xadd(stream, {"type": "sync"})
    stats = await asyncio.wait_for(
        run_loop(
            redis,
            "w1",
            stop=stop,
            handler=handler,
            reconcile=reconcile,
            stream=stream,
            block_ms=200,
            clock=clock,
        ),
        timeout=30,
    )
    assert calls == ["failed", "failed", "ok"]
    assert stats.messages == 1 and stats.reconcile_failures == 2
    assert await _pending(redis, stream) == 0  # ACKed although embedding failed
    assert await redis.xlen(dlq_stream(stream)) == 0
    assert len(await fetch("SELECT 1 FROM experiments WHERE status = 'published'")) == 3
    assert len(await fetch("SELECT 1 FROM rag_chunks")) == 5


async def test_python_m_app_processes_message_and_exits_on_sigterm(
    db_url: str, redis: Redis, stream: str
) -> None:
    env = {
        **os.environ,
        "DATABASE_URL": db_url,
        "INTERNAL_API_TOKEN": "",  # reconcile fails fast (config) — the loop must keep going
        "PYTHONUNBUFFERED": "1",
    }
    await redis.xadd(stream, {"type": "sync", "requested_by": "test"})
    proc = subprocess.Popen(
        [sys.executable, "-m", "app", "--stream", stream],
        cwd=WORKER_DIR,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        for _ in range(200):
            groups = await redis.xinfo_groups(stream)
            done = any(
                g["name"] == CONTENT_GROUP
                and g["pending"] == 0
                and (g.get("entries-read") or 0) >= 1
                for g in groups
            )
            if done or proc.poll() is not None:
                break
            await asyncio.sleep(0.1)
        assert proc.poll() is None, proc.communicate()[1][-2000:]
        proc.send_signal(signal.SIGTERM)
        out, err = await asyncio.to_thread(proc.communicate, timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert proc.returncode == 0, err[-2000:]
    assert '"service": "worker"' in out
    # The default handler syncs the repo's real content/: the outcome (done or dlq) depends
    # on that content, so only "processed and ACKed" is asserted here.
    assert "events:content message=" in err
    assert "worker loop stopped messages=1" in err
    assert "INTERNAL_API_TOKEN" in err  # reconcile failure was logged, not fatal
    assert await _pending(redis, stream) == 0

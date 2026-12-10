"""Worker loop (`python -m app`): consume → sync → reconcile, failures, graceful SIGTERM."""

import asyncio
import json
import logging
import os
import signal
import subprocess
import sys
import time
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from redis.asyncio import Redis
from tests.content_helpers import fetch, sync
from tests.fake_embedder import FakeEmbedder

from app.ai_client import AiClient, AiServiceError
from app.content.consumer import CONTENT_GROUP, ContentEvent
from app.content.embed import STOP_REASON, EmbedReport, run_reconcile
from app.content.sync import SyncReport
from app.runner import (
    READ_BLOCK_MS,
    RECONCILE_BACKOFF_START_SEC,
    REDIS_CONNECT_TIMEOUT_SEC,
    REDIS_SOCKET_TIMEOUT_SEC,
    ReconcileSchedule,
    redis_client,
    run_loop,
)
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
    # The advisor loops run too (F-ADV): isolated attempt stream and daily-job keys.
    attempt_stream = f"{stream}:attempt"
    daily_prefix = f"{stream}:daily"
    await redis.xadd(stream, {"type": "sync", "requested_by": "test"})
    await redis.xadd(
        attempt_stream,
        {
            "attempt_id": "1",
            "user_id": "1",
            "question_id": "1",
            "is_correct": "0",
            "context": "experiment",
        },
    )
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "app",
            "--stream",
            stream,
            "--attempt-stream",
            attempt_stream,
            "--daily-prefix",
            daily_prefix,
        ],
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
            daily_done = await redis.get(f"{daily_prefix}:last") is not None
            attempt_read = await redis.exists(attempt_stream) and any(
                (g.get("entries-read") or 0) >= 1 for g in await redis.xinfo_groups(attempt_stream)
            )
            if (done and daily_done and attempt_read) or proc.poll() is not None:
                break
            await asyncio.sleep(0.1)
        assert proc.poll() is None, proc.communicate()[1][-2000:]
        proc.send_signal(signal.SIGTERM)
        out, err = await asyncio.to_thread(proc.communicate, timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        leftovers = [k async for k in redis.scan_iter(f"{daily_prefix}:*")]
        await redis.delete(attempt_stream, dlq_stream(attempt_stream), *leftovers)
    assert proc.returncode == 0, err[-2000:]
    # stdout = line-delimited JSON: the startup payload first, then JSON log records
    lines = [json.loads(line) for line in out.splitlines() if line.strip()]
    assert lines[0]["service"] == "worker" and lines[0]["status"] == "ready"
    logs = lines[1:]
    assert logs and all(
        rec["service"] == "worker" and {"timestamp", "level", "logger", "trace_id"} <= rec.keys()
        for rec in logs
    )
    messages = [rec["message"] for rec in logs]
    # The default handler syncs the repo's real content/: the outcome (done or dlq) depends
    # on that content, so only "processed and ACKed" is asserted here.
    assert any(m.startswith("events:content message=") for m in messages)
    assert any(m.startswith("worker loop stopped messages=1") for m in messages)
    assert any("INTERNAL_API_TOKEN" in m for m in messages)  # reconcile failure: logged
    # advisor: the token is unset → the attempt stays pending for a retry (not DLQ, no crash)
    assert any(
        m.startswith("events:attempt message=")
        and "status=retry" in m
        and "AiServiceConfigError" in m
        for m in messages
    )
    assert any(m.startswith("advisor daily slot=") and "status=done" in m for m in messages)
    assert any(m.startswith("advisor loop stopped") for m in messages)
    assert "Traceback" not in err
    assert await _pending(redis, stream) == 0


# -- SIGTERM during an AI request, Redis socket timeouts ---------------------------


async def test_stop_during_a_stuck_ai_request_ends_the_loop_within_seconds(
    db_url: str, content_root: Path, redis: Redis, stream: str
) -> None:
    await sync(content_root)
    in_flight = asyncio.Event()

    async def ai(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(
                200, json={"data": {"model": "mock", "dim": 1536, "ai_mode": "mock"}}
            )
        in_flight.set()
        await asyncio.sleep(60)  # stuck until the 60 s read timeout
        raise AssertionError("not reached")

    reports: list[EmbedReport] = []

    async def reconcile(stop_event: asyncio.Event) -> EmbedReport:
        client = AiClient(
            "http://ai.internal", "t", transport=httpx.MockTransport(ai), stop=stop_event
        )
        async with client:
            reports.append(await run_reconcile(client, stop=stop_event))
        return reports[-1]

    stop = asyncio.Event()
    loop_task = asyncio.create_task(
        run_loop(redis, "w1", stop=stop, reconcile=reconcile, stream=stream, block_ms=200)
    )
    await asyncio.wait_for(in_flight.wait(), timeout=10)
    began = time.monotonic()
    stop.set()  # what SIGTERM does in serve()
    stats = await asyncio.wait_for(loop_task, timeout=5)
    assert time.monotonic() - began < 2.0
    assert stats.reconciles == 1 and stats.reconcile_failures == 0  # stopped, not failed
    [report] = reports
    assert report.errors == []
    assert {e.reason for e in report.experiments} == {STOP_REASON}
    assert await fetch("SELECT 1 FROM rag_chunks") == []


async def test_redis_client_has_socket_timeouts() -> None:
    assert REDIS_SOCKET_TIMEOUT_SEC >= READ_BLOCK_MS / 1000 + 5
    client = redis_client("redis://127.0.0.1:6379/0")
    try:
        kwargs = client.connection_pool.connection_kwargs
        assert kwargs["socket_connect_timeout"] == REDIS_CONNECT_TIMEOUT_SEC
        assert kwargs["socket_timeout"] == REDIS_SOCKET_TIMEOUT_SEC
    finally:
        await client.aclose()


async def test_half_open_redis_times_out_into_the_usual_backoff(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A peer that accepts TCP but never answers (half-open / failover): the socket timeout
    raises a RedisError, so the loop backs off and still stops promptly."""

    async def silent(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await reader.read()
        finally:
            writer.close()

    server = await asyncio.start_server(silent, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    client = redis_client(f"redis://127.0.0.1:{port}/0", socket_timeout=0.2)

    async def reconcile(stop_event: asyncio.Event) -> EmbedReport:
        return EmbedReport(dry_run=False, only=None, all=False)

    stop = asyncio.Event()
    caplog.set_level(logging.WARNING, logger="app.runner")
    try:
        loop_task = asyncio.create_task(
            run_loop(client, "w1", stop=stop, reconcile=reconcile, stream="test:silent")
        )
        deadline = time.monotonic() + 5
        while "redis read failed (TimeoutError)" not in caplog.text:
            assert time.monotonic() < deadline, caplog.text
            assert not loop_task.done()
            await asyncio.sleep(0.05)
        stop.set()  # during the 1 s backoff wait
        stats = await asyncio.wait_for(loop_task, timeout=2)
        assert stats.messages == 0
    finally:
        await client.aclose()
        server.close()
        await server.wait_closed()

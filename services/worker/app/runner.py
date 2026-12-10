"""Worker main loop: consume `events:content` and keep `rag_chunks` reconciled (F-TA-2).

`serve` also runs the advisor loops next to it (F-ADV, `app.advisor`): the `events:attempt`
consumer and the KST 06:00 daily job. All loops share the Redis client and the `stop` event;
if one of them crashes, `stop` is set so the others end too and the error is raised.

- Messages are syncs (`app.content.consumer`). A sync that commits schedules a reconcile
  right away. A reconcile failure never changes the message outcome: the sync already
  committed, so the message is ACKed and the reconcile is retried by this loop.
- Reconcile runs at start, after each committed sync, every `RECONCILE_INTERVAL_SEC`
  (catches AI-side model changes) and, after a failure or an incomplete/busy run, again
  with backoff (`RECONCILE_BACKOFF_*`).
- `stop` (set by SIGTERM/SIGINT in `serve`) ends the loop after the current message; a
  running reconcile stops between experiments, and its AI request or retry wait is
  abandoned at once (`AiClient(stop=…)`). XREADGROUP blocks at most `READ_BLOCK_MS`; the
  Redis socket timeout (`REDIS_SOCKET_TIMEOUT_SEC`) turns a half-open connection into a
  RedisError → the usual backoff, instead of hanging until TCP keepalive gives up.
"""

import asyncio
import logging
import os
import signal
import socket
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.advisor.consumer import AdvisorCaller, run_attempt_loop
from app.advisor.daily import DAILY_PREFIX, DailyKeys, run_daily_loop
from app.ai_client import AiClient
from app.content.consumer import CONTENT_GROUP, SyncHandler, consume_once, handle_content_event
from app.content.embed import EmbedReport, run_reconcile
from campus_common.config import get_settings
from campus_common.db import dispose_engine
from campus_common.redis import STREAM_EVENTS_ATTEMPT, STREAM_EVENTS_CONTENT

logger = logging.getLogger("app.runner")

READ_BLOCK_MS = 2_000
RECONCILE_INTERVAL_SEC = 30 * 60
RECONCILE_BACKOFF_START_SEC = 30.0
RECONCILE_BACKOFF_MAX_SEC = 10 * 60.0
REDIS_BACKOFF_MAX_SEC = 30.0
REDIS_CONNECT_TIMEOUT_SEC = 5.0
REDIS_SOCKET_TIMEOUT_SEC = READ_BLOCK_MS / 1000 + 5.0  # must outlast the XREADGROUP block

Reconcile = Callable[[asyncio.Event], Awaitable[EmbedReport]]


async def default_reconcile(stop: asyncio.Event) -> EmbedReport:
    async with AiClient.from_settings(stop=stop) as client:
        return await run_reconcile(client, stop=stop)


def redis_client(
    url: str,
    *,
    connect_timeout: float = REDIS_CONNECT_TIMEOUT_SEC,
    socket_timeout: float = REDIS_SOCKET_TIMEOUT_SEC,
) -> Redis:
    return Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=connect_timeout,
        socket_timeout=socket_timeout,
    )


@dataclass
class ReconcileSchedule:
    next_at: float
    failures: int = 0

    def request_now(self, now: float) -> None:
        self.next_at = min(self.next_at, now)

    def succeeded(self, now: float) -> None:
        self.failures = 0
        self.next_at = now + RECONCILE_INTERVAL_SEC

    def failed(self, now: float) -> float:
        self.failures += 1
        delay = min(
            RECONCILE_BACKOFF_START_SEC * 2 ** (self.failures - 1), RECONCILE_BACKOFF_MAX_SEC
        )
        self.next_at = now + delay
        return delay


@dataclass
class LoopStats:
    messages: int = 0
    syncs_committed: int = 0
    reconciles: int = 0
    reconcile_failures: int = 0


async def _reconcile_once(
    reconcile: Reconcile,
    schedule: ReconcileSchedule,
    stats: LoopStats,
    stop: asyncio.Event,
    clock: Callable[[], float],
) -> None:
    stats.reconciles += 1
    try:
        report = await reconcile(stop)
    except Exception as exc:  # AI down, token unset, DB error: retry with backoff
        if stop.is_set():  # interrupted by shutdown, not a failure (the loop ends now)
            logger.info("rag reconcile stopped (%s)", type(exc).__name__)
            return
        stats.reconcile_failures += 1
        delay = schedule.failed(clock())
        logger.warning(
            "rag reconcile failed (%s: %s) — retry in %.0fs", type(exc).__name__, exc, delay
        )
        return
    if report.ok:
        schedule.succeeded(clock())
        return
    if stop.is_set():
        logger.info("rag reconcile stopped (%d experiment(s) left)", len(report.failed))
        return
    stats.reconcile_failures += 1
    delay = schedule.failed(clock())
    logger.warning(
        "rag reconcile %s (%d experiment(s) left) — retry in %.0fs",
        report.status,
        len(report.failed),
        delay,
    )


async def run_loop(
    redis: Redis,
    consumer: str,
    *,
    stop: asyncio.Event,
    handler: SyncHandler = handle_content_event,
    reconcile: Reconcile = default_reconcile,
    stream: str = STREAM_EVENTS_CONTENT,
    group: str = CONTENT_GROUP,
    block_ms: int = READ_BLOCK_MS,
    clock: Callable[[], float] = time.monotonic,
) -> LoopStats:
    """Run until `stop` is set. Returns counters (for logs and tests)."""
    stats = LoopStats()
    schedule = ReconcileSchedule(next_at=clock())  # reconcile once at start
    redis_failures = 0
    logger.info("worker loop started consumer=%s stream=%s group=%s", consumer, stream, group)
    while not stop.is_set():
        if clock() >= schedule.next_at:
            await _reconcile_once(reconcile, schedule, stats, stop, clock)
            continue
        try:
            outcomes = await consume_once(
                redis, consumer, handler=handler, stream=stream, group=group, block_ms=block_ms
            )
        except (RedisError, OSError) as exc:
            redis_failures += 1
            delay = min(2.0 ** (redis_failures - 1), REDIS_BACKOFF_MAX_SEC)
            logger.warning("redis read failed (%s) — retry in %.0fs", type(exc).__name__, delay)
            try:
                await asyncio.wait_for(stop.wait(), timeout=delay)
            except TimeoutError:
                pass
            continue
        redis_failures = 0
        for outcome in outcomes:
            stats.messages += 1
            logger.info(
                "events:content message=%s status=%s reason=%s",
                outcome.message_id,
                outcome.status,
                outcome.reason or "-",
            )
            if outcome.report is not None and outcome.report.committed:
                stats.syncs_committed += 1
                schedule.request_now(clock())
    logger.info("worker loop stopped messages=%d reconciles=%d", stats.messages, stats.reconciles)
    return stats


def consumer_name() -> str:
    return f"{socket.gethostname()}-{os.getpid()}"


async def _gather_or_stop(stop: asyncio.Event, *aws: Awaitable[object]) -> list[object]:
    tasks = [asyncio.ensure_future(aw) for aw in aws]
    try:
        return list(await asyncio.gather(*tasks))
    except BaseException:
        stop.set()  # one loop crashed (or we were cancelled): end the others too
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


async def serve(
    *,
    stream: str = STREAM_EVENTS_CONTENT,
    attempt_stream: str = STREAM_EVENTS_ATTEMPT,
    daily_prefix: str = DAILY_PREFIX,
) -> LoopStats:
    """Run the loops with SIGTERM/SIGINT → graceful stop (exit after the current work)."""
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    signals = (signal.SIGTERM, signal.SIGINT)
    for sig in signals:
        loop.add_signal_handler(sig, stop.set)
    redis = redis_client(get_settings().redis_url.get_secret_value())
    advisor = AdvisorCaller(stop)
    consumer = consumer_name()
    try:
        stats, _, _ = await _gather_or_stop(
            stop,
            run_loop(redis, consumer, stop=stop, stream=stream),
            run_attempt_loop(redis, consumer, stop=stop, call=advisor, stream=attempt_stream),
            run_daily_loop(redis, stop=stop, keys=DailyKeys(daily_prefix)),
        )
        assert isinstance(stats, LoopStats)
        return stats
    finally:
        for sig in signals:
            loop.remove_signal_handler(sig)
        await advisor.aclose()
        await redis.aclose()
        await dispose_engine()

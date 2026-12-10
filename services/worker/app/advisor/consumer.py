"""`events:attempt` consumer (group `advisor`, 04-api.md §4).

Message fields (all strings, Core `POST /questions/{id}/attempts` → Worker), all required:

    attempt_id   quiz_attempts.id
    user_id      users.id (email-verified users only, D32)
    question_id  questions.id
    is_correct   "1" | "0"
    context      "experiment" | "review" | "advisor"

Each message becomes one AI call `POST /ai/v1/internal/advisor/run {user_id, trigger: "attempt",
attempt_id}`. The AI is idempotent (`advisor:reviewed:{attempt_id}`, one `assigned` task per
user·experiment·misconception), so redelivery is harmless. Routing:

- 200 (`completed`·`skipped`·`failed` — `failed` is permanent and recorded in `agent_runs`) → ACK
- missing/malformed fields, 400 (and 422) → `dlq:events:attempt` at once
- 403, 408, 429, 5xx, connection failure, timeout, a malformed 200 → stays pending; a later
  pass retries it (XAUTOCLAIM after 60 s idle); the failure of the last allowed delivery
  (1 + MAX_RETRIES) goes to the DLQ — the same rule as `events:content` (`app.streams`)

The client makes no retries of its own (`max_retries=0`): one delivery = one AI call, and the
retry pace is the stream's. Messages of one pass run concurrently (order is not guaranteed by
contract). `run_attempt_loop` also trims the stream (`XTRIM MAXLEN ~ 100000`) periodically.
"""

import asyncio
import logging
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.ai_client import AdvisorRun, AiClient, AiServiceError, AiServiceStopped
from app.streams import DEFAULT_RECLAIM_IDLE_MS, MAX_RETRIES, claim_and_read, deliveries, to_dlq
from campus_common.redis import STREAM_EVENTS_ATTEMPT

logger = logging.getLogger("app.advisor.consumer")

ADVISOR_GROUP = "advisor"
READ_COUNT = 8  # messages per pass, processed concurrently
TRIM_MAXLEN = 100_000
TRIM_INTERVAL_SEC = 5 * 60
# Live mode: up to 5 LLM steps × 15 s + DB work on the AI side (ai `app.advisor.live`).
ADVISOR_READ_TIMEOUT_SEC = 90.0
REDIS_BACKOFF_MAX_SEC = 30.0
PERMANENT_STATUS = frozenset({400, 422})  # the request itself is wrong: retrying cannot help
CONTEXTS = frozenset({"experiment", "review", "advisor"})
INT64_MAX = (1 << 63) - 1
_ID_RE = re.compile(r"^[1-9][0-9]{0,18}$")


class InvalidAttemptEvent(ValueError):
    pass


@dataclass(frozen=True)
class AttemptEvent:
    attempt_id: int
    user_id: int
    question_id: int
    is_correct: bool
    context: str


@dataclass(frozen=True)
class AttemptOutcome:
    message_id: str
    status: str  # done | dlq | retry | stopped
    reason: str | None = None
    run: AdvisorRun | None = None


AdvisorCall = Callable[[AttemptEvent], Awaitable[AdvisorRun]]


def _id(fields: Mapping[str, str], name: str) -> int:
    raw = fields.get(name)
    if raw is None:
        raise InvalidAttemptEvent(f"{name}이(가) 없습니다")
    if not _ID_RE.fullmatch(raw) or int(raw) > INT64_MAX:
        raise InvalidAttemptEvent(f"{name}은(는) 양의 정수여야 합니다")
    return int(raw)


def parse_attempt_event(fields: Mapping[str, str]) -> AttemptEvent:
    """All five fields are required (04-api.md §4). Unknown extra fields are ignored."""
    attempt_id = _id(fields, "attempt_id")
    user_id = _id(fields, "user_id")
    question_id = _id(fields, "question_id")
    is_correct = fields.get("is_correct")
    if is_correct not in {"0", "1"}:
        raise InvalidAttemptEvent("is_correct는 0 또는 1이어야 합니다")
    context = fields.get("context")
    if context not in CONTEXTS:
        raise InvalidAttemptEvent("context는 experiment·review·advisor 중 하나여야 합니다")
    return AttemptEvent(
        attempt_id=attempt_id,
        user_id=user_id,
        question_id=question_id,
        is_correct=is_correct == "1",
        context=context,
    )


class AdvisorCaller:
    """Default `AdvisorCall`: one AI client for the loop's lifetime, created on first use.

    An unset `INTERNAL_API_TOKEN` raises `AiServiceConfigError` on every call (→ retry, then
    DLQ), the same as a 403 — the deployment is wrong, not the message."""

    def __init__(self, stop: asyncio.Event, factory: Callable[..., AiClient] | None = None):
        self._stop = stop
        self._factory = factory or AiClient.from_settings
        self._client: AiClient | None = None

    async def __call__(self, event: AttemptEvent) -> AdvisorRun:
        if self._client is None:
            self._client = self._factory(
                stop=self._stop, max_retries=0, read_timeout_sec=ADVISOR_READ_TIMEOUT_SEC
            )
        return await self._client.advisor_run(
            user_id=event.user_id, trigger="attempt", attempt_id=event.attempt_id
        )

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


def _failure_reason(exc: Exception) -> str:
    """Safe to log and store: a status and error code or a type name, never a message body."""
    if isinstance(exc, AiServiceError) and exc.status is not None:
        return f"http_{exc.status} {exc.code or '-'}"
    return type(exc).__name__  # connection failure, timeout, config (token unset), …


async def _process(
    redis: Redis,
    stream: str,
    group: str,
    message_id: str,
    fields: dict[str, str] | None,
    call: AdvisorCall,
    max_retries: int,
) -> AttemptOutcome:
    if fields is None:  # trimmed/deleted while pending
        await redis.xack(stream, group, message_id)
        return AttemptOutcome(message_id, "done", "deleted")
    count = await deliveries(redis, stream, group, message_id)
    if count > max_retries + 1:
        # Earlier deliveries never finished (worker killed mid-call): safety net.
        reason = f"max_retries({max_retries}): {count - 1}회 전달 후 실패"
        await to_dlq(redis, stream, group, message_id, fields, reason)
        return AttemptOutcome(message_id, "dlq", reason)
    try:
        event = parse_attempt_event(fields)
    except InvalidAttemptEvent as exc:
        reason = f"invalid_event: {exc}"
        await to_dlq(redis, stream, group, message_id, fields, reason)
        return AttemptOutcome(message_id, "dlq", reason)
    try:
        run = await call(event)
    except AiServiceStopped:
        return AttemptOutcome(message_id, "stopped")  # shutdown: stays pending, not a failure
    except Exception as exc:  # AiServiceError (status) or an unexpected client error
        reason = _failure_reason(exc)
        if isinstance(exc, AiServiceError) and exc.status in PERMANENT_STATUS:
            await to_dlq(redis, stream, group, message_id, fields, reason)
            return AttemptOutcome(message_id, "dlq", reason)
        if count >= max_retries + 1:
            reason = f"max_retries({max_retries}): {reason}"
            await to_dlq(redis, stream, group, message_id, fields, reason)
            return AttemptOutcome(message_id, "dlq", reason)
        return AttemptOutcome(message_id, "retry", reason)
    await redis.xack(stream, group, message_id)
    return AttemptOutcome(message_id, "done", run.reason, run)


async def consume_once(
    redis: Redis,
    consumer: str,
    *,
    call: AdvisorCall,
    stream: str = STREAM_EVENTS_ATTEMPT,
    group: str = ADVISOR_GROUP,
    count: int = READ_COUNT,
    block_ms: int | None = None,
    reclaim_idle_ms: int = DEFAULT_RECLAIM_IDLE_MS,
    max_retries: int = MAX_RETRIES,
) -> list[AttemptOutcome]:
    """Reclaim idle pending messages, read new ones, process them concurrently (one pass)."""
    messages = await claim_and_read(
        redis,
        stream,
        group,
        consumer,
        count=count,
        block_ms=block_ms,
        reclaim_idle_ms=reclaim_idle_ms,
    )
    results = await asyncio.gather(
        *(
            _process(redis, stream, group, message_id, fields, call, max_retries)
            for message_id, fields in messages
        ),
        return_exceptions=True,
    )
    outcomes: list[AttemptOutcome] = []
    for result in results:
        if isinstance(result, BaseException):
            raise result  # Redis failure (the others finished): the loop backs off
        outcomes.append(result)
    return outcomes


async def trim(redis: Redis, stream: str = STREAM_EVENTS_ATTEMPT) -> int:
    """`XTRIM <stream> MAXLEN ~ 100000` — approximate, so Redis trims whole nodes cheaply."""
    return int(await redis.xtrim(stream, maxlen=TRIM_MAXLEN, approximate=True))


@dataclass
class AttemptLoopStats:
    messages: int = 0
    acked: int = 0
    dead_lettered: int = 0
    retries: int = 0
    trims: int = 0


async def run_attempt_loop(
    redis: Redis,
    consumer: str,
    *,
    stop: asyncio.Event,
    call: AdvisorCall,
    stream: str = STREAM_EVENTS_ATTEMPT,
    group: str = ADVISOR_GROUP,
    block_ms: int = 2_000,
    reclaim_idle_ms: int = DEFAULT_RECLAIM_IDLE_MS,
    trim_interval_sec: float = TRIM_INTERVAL_SEC,
    clock: Callable[[], float] = time.monotonic,
) -> AttemptLoopStats:
    """Run until `stop` is set (the current pass finishes; in-flight AI calls end at once
    through `AiClient(stop=…)` and stay pending)."""
    stats = AttemptLoopStats()
    next_trim = clock()  # trim once at start
    redis_failures = 0
    logger.info("advisor loop started consumer=%s stream=%s group=%s", consumer, stream, group)
    while not stop.is_set():
        try:
            if clock() >= next_trim:
                stats.trims += 1
                removed = await trim(redis, stream)
                next_trim = clock() + trim_interval_sec
                if removed:
                    logger.info("%s trimmed %d entries", stream, removed)
            outcomes = await consume_once(
                redis,
                consumer,
                call=call,
                stream=stream,
                group=group,
                block_ms=block_ms,
                reclaim_idle_ms=reclaim_idle_ms,
            )
        except (RedisError, OSError) as exc:
            redis_failures += 1
            delay = min(2.0 ** (redis_failures - 1), REDIS_BACKOFF_MAX_SEC)
            logger.warning("advisor redis failed (%s) — retry in %.0fs", type(exc).__name__, delay)
            try:
                await asyncio.wait_for(stop.wait(), timeout=delay)
            except TimeoutError:
                pass
            continue
        redis_failures = 0
        for outcome in outcomes:
            stats.messages += 1
            if outcome.status == "done":
                stats.acked += 1
            elif outcome.status == "dlq":
                stats.dead_lettered += 1
            elif outcome.status == "retry":
                stats.retries += 1
            run = outcome.run
            logger.info(
                "events:attempt message=%s status=%s advisor=%s reason=%s assignments=%d "
                "reviews_updated=%d",
                outcome.message_id,
                outcome.status,
                run.status if run else "-",
                outcome.reason or "-",
                len(run.assignment_ids) if run else 0,
                run.reviews_updated if run else 0,
            )
    logger.info(
        "advisor loop stopped messages=%d acked=%d dlq=%d",
        stats.messages,
        stats.acked,
        stats.dead_lettered,
    )
    return stats

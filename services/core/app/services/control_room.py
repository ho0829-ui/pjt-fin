"""Business logic for the `control_room` domain (S24, F-CTRL step 1, D44(14), D45 M10).

Metrics (public): computed from Redis (+ the live golden bell event from the DB) and cached
for 5 s in Redis ``cache:control_room:metrics`` so every Core server shares one copy.
Prometheus is step 2: its fields are null and ``source = redis_only``.

A value Redis could not give is null where the contract allows it. The non-null fields get
fixed stand-ins (coordinator decision, report "Redis 장애 시 null 불가 필드의 대체값"):
``campus_online`` and ``tokens_today`` → 0, ``cache.enabled`` → true, a queue whose
pending and DLQ both failed is left out (one failed → that one 0). Each stand-in is logged
once per outage. When Redis cannot be reached the first read fails and nothing else is sent
to Redis for that request (one timeout per poll, not one per round).

Cache toggle (admin + ``CONTROL_ROOM_DEMO=1``): off = ``SET control:cache_off EX duration``,
on = ``DEL``; either way the metrics cache is dropped and the generation
``control:metrics_gen`` is bumped in the same transaction. A poll reads the generation with
the cache, before it computes, and stores its result only if the generation is unchanged
(Lua compare-and-set): a slow computation that read the switch before a toggle cannot put
the old ``cache.enabled`` back for 5 s.
"""

import logging
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import control_room as repo
from app.response_cache import CACHE_OFF_KEY
from app.schemas.control_room import (
    AiStats,
    CacheStats,
    CacheToggleState,
    ControlRoomMetrics,
    GoldenBellStats,
    QueueStats,
    RealtimeStats,
    ServiceInstances,
    Traffic,
)
from campus_common.config import Settings
from campus_common.redis import cache_key
from campus_common.time import utc_now

logger = logging.getLogger(__name__)

METRICS_CACHE_KEY = cache_key("control_room", "metrics")
METRICS_CACHE_TTL_SEC = 5
METRICS_CACHE_CONTROL = f"public, max-age={METRICS_CACHE_TTL_SEC}"
METRICS_GEN_KEY = "control:metrics_gen"
# KEYS: metrics cache, generation. ARGV: generation read before computing ("" = none),
# metrics JSON, TTL. Stores only if no toggle happened in between.
_STORE_IF_SAME_GEN = """
local gen = redis.call('GET', KEYS[2]) or ''
if gen ~= ARGV[1] then
  return 0
end
redis.call('SET', KEYS[1], ARGV[2], 'EX', ARGV[3])
return 1
"""
SERVICES = ("core", "ai", "realtime", "worker")


class _FallbackLog:
    """Warn once per cause while it lasts; log again after it has recovered."""

    def __init__(self) -> None:
        self.active: set[str] = set()

    def update(self, failures: set[str]) -> None:
        for cause in sorted(failures - self.active):
            logger.warning("control room metrics: %s unavailable from redis; using fallback", cause)
        for cause in sorted(self.active - failures):
            logger.info("control room metrics: %s recovered", cause)
        self.active = set(failures)


_fallbacks = _FallbackLog()


async def _live_event(session: AsyncSession) -> int | None:
    try:
        event_id = await repo.live_event_id(session)
        await session.commit()
        return event_id
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("control room metrics: live event lookup failed (%s)", type(exc).__name__)
        return None


def build_metrics(
    readings: repo.RedisReadings,
    *,
    live_event: int | None,
    settings: Settings,
    now: datetime,
) -> ControlRoomMetrics:
    cache_off = readings.cache_off_pttl_ms is not None and readings.cache_off_pttl_ms != -2
    disabled_until = None
    if cache_off and readings.cache_off_pttl_ms is not None and readings.cache_off_pttl_ms > 0:
        disabled_until = now + timedelta(milliseconds=readings.cache_off_pttl_ms)
    hit_rate = None
    if readings.cache_hits is not None and readings.cache_misses is not None:
        total = readings.cache_hits + readings.cache_misses
        hit_rate = round(readings.cache_hits / total, 4) if total else None
    golden_bell_online = readings.gb_online if live_event is not None else None
    answers_per_sec = (
        round(readings.gb_answers_per_sec, 2)
        if live_event is not None and readings.gb_answers_per_sec is not None
        else None
    )
    return ControlRoomMetrics(
        generated_at=now,
        source="redis_only",
        services=[ServiceInstances(name=name, instances=None, up=None) for name in SERVICES],
        traffic=Traffic(rps=None, p95_ms=None, error_rate=None),
        realtime=RealtimeStats(
            campus_online=readings.campus_online or 0,
            golden_bell_online=golden_bell_online,
            connections=None,
            messages_per_sec=None,
        ),
        cache=CacheStats(
            enabled=not cache_off,
            disabled_until=disabled_until,
            hit_rate=hit_rate,
            toggle_available=settings.control_room_demo,
        ),
        ai=AiStats(
            mode=settings.llm_mode,
            llm_up=None,
            tokens_today=readings.tokens_today or 0,
            budget_tokens=settings.ai_daily_budget_tokens,
            cache_hit_rate=None,
        ),
        queues=[
            QueueStats(stream=q.stream, pending=q.pending or 0, dlq=q.dlq or 0)
            for q in readings.queues
            if q.pending is not None or q.dlq is not None
        ],
        golden_bell=GoldenBellStats(live_event_id=live_event, answers_per_sec=answers_per_sec),
    )


async def _cached(redis: Redis) -> tuple[ControlRoomMetrics | None, str | None]:
    """(cached metrics, generation). Generation ``None`` = Redis could not be reached."""
    try:
        raw, generation = await redis.mget(METRICS_CACHE_KEY, METRICS_GEN_KEY)
    except (RedisError, OSError):
        return None, None
    if raw is None:
        return None, generation or ""
    try:
        return ControlRoomMetrics.model_validate_json(raw), generation or ""
    except ValueError:
        return None, generation or ""


async def _store(redis: Redis, metrics: ControlRoomMetrics, generation: str) -> None:
    try:
        stored = await redis.eval(
            _STORE_IF_SAME_GEN,
            2,
            METRICS_CACHE_KEY,
            METRICS_GEN_KEY,
            generation,
            metrics.model_dump_json(),
            str(METRICS_CACHE_TTL_SEC),
        )
    except (RedisError, OSError):
        return  # already counted as a failure if Redis is down
    if not stored:
        logger.debug("control room metrics: toggled while computing; not cached")


async def get_metrics(
    session: AsyncSession, redis: Redis, settings: Settings
) -> ControlRoomMetrics:
    cached, generation = await _cached(redis)
    if cached is not None:
        return cached
    live_event = await _live_event(session)
    readings = (
        await repo.read_redis(redis, live_event=live_event)
        if generation is not None
        else repo.unreachable_readings()
    )
    _fallbacks.update(readings.failures)
    metrics = build_metrics(readings, live_event=live_event, settings=settings, now=utc_now())
    if generation is not None and readings.reachable:
        await _store(redis, metrics, generation)
    return metrics


async def toggle_cache(redis: Redis, *, enabled: bool, duration_sec: int) -> CacheToggleState:
    changed_at = utc_now().astimezone(UTC)
    async with redis.pipeline(transaction=True) as pipe:
        if enabled:
            pipe.delete(CACHE_OFF_KEY)
        else:
            pipe.set(CACHE_OFF_KEY, changed_at.isoformat(), ex=duration_sec)
        pipe.delete(METRICS_CACHE_KEY)
        pipe.incr(METRICS_GEN_KEY)  # a poll computing right now must not store its result
        await pipe.execute()
    logger.info("control room cache %s (duration_sec=%s)", "on" if enabled else "off", duration_sec)
    return CacheToggleState(
        enabled=enabled,
        disabled_until=None if enabled else changed_at + timedelta(seconds=duration_sec),
        changed_at=changed_at,
    )

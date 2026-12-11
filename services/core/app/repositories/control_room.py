"""Redis/DB reads for the control room (S24, F-CTRL step 1 — ``source = redis_only``).

Every Redis read goes through a few pipelines (``raise_on_error=False``): a failed command
only blanks its own value (``None``). A lost connection blanks all of them and stops there
(no further round is sent, so an outage costs one timeout, not one per round). The caller
decides what a blank becomes (D45 M10, coordinator decision on non-null fields).

Server counts follow the Realtime rule (no ``KEYS``/``SCAN``): members of a Sorted Set whose
score (Redis ``TIME`` ms) is within the last 10 s, then their per-server Hashes.
- campus: ``presence:instances`` → ``presence:inst:{instance}`` field ``_total``
- golden bell: ``gb:{id}:instances`` → ``gb:{id}:stats:{instance}`` ``online`` and
  ``answers_per_sec`` (sums)
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.content_admin import CONTENT_GROUP, group_backlog, is_missing_stream
from app.response_cache import CACHE_OFF_KEY, STATS_BUCKET_SEC, stats_bucket, stats_key
from campus_common.models.golden_bell import GbEvent
from campus_common.redis import (
    PRESENCE_INSTANCES_KEY,
    STREAM_EVENTS_ATTEMPT,
    STREAM_EVENTS_CONTENT,
    ai_budget_key,
    dlq_stream,
    presence_inst_key,
)
from campus_common.time import service_date

PRESENCE_WINDOW_MS = 10_000
PRESENCE_TOTAL_FIELD = "_total"
HIT_RATE_WINDOW_SEC = 60
ADVISOR_GROUP = "advisor"
# (stream, consumer group) shown in `queues`, in this order.
QUEUES: tuple[tuple[str, str], ...] = (
    (STREAM_EVENTS_ATTEMPT, ADVISOR_GROUP),
    (STREAM_EVENTS_CONTENT, CONTENT_GROUP),
)


def gb_instances_key(event_id: int) -> str:
    return f"gb:{event_id}:instances"


def gb_stats_key(event_id: int, instance: str) -> str:
    return f"gb:{event_id}:stats:{instance}"


async def live_event_id(session: AsyncSession) -> int | None:
    """The live golden bell event (at most one is live, D44(7))."""
    return (
        await session.execute(
            select(GbEvent.id).where(GbEvent.status == "live").order_by(GbEvent.id.desc()).limit(1)
        )
    ).scalar_one_or_none()


@dataclass
class QueueReading:
    stream: str
    pending: int | None
    dlq: int | None


@dataclass
class RedisReadings:
    """Raw values; ``None`` = could not be read. ``failures`` names what failed."""

    cache_off_pttl_ms: int | None = None
    tokens_today: int | None = None
    queues: list[QueueReading] = field(default_factory=list)
    cache_hits: int | None = None
    cache_misses: int | None = None
    campus_online: int | None = None
    gb_online: int | None = None
    gb_answers_per_sec: float | None = None
    failures: set[str] = field(default_factory=set)
    # False: Redis could not be reached at all (connection error, timeout).
    reachable: bool = True


UNREACHABLE = "connection"


def unreachable_readings() -> RedisReadings:
    """Redis could not be reached: every value blank, one failure cause for the log."""
    return RedisReadings(
        queues=[QueueReading(stream=stream, pending=None, dlq=None) for stream, _ in QUEUES],
        failures={UNREACHABLE},
        reachable=False,
    )


def _int(value: Any) -> int:
    """A Redis counter value; missing or unreadable counts as 0 (never negative)."""
    try:
        return max(0, int(value)) if value not in (None, "") else 0
    except (TypeError, ValueError):
        return 0


def _float(value: Any) -> float:
    try:
        return max(0.0, float(value)) if value not in (None, "") else 0.0
    except (TypeError, ValueError):
        return 0.0


def _ok(value: Any) -> bool:
    return not isinstance(value, BaseException)


async def _execute(
    redis: Redis, commands: Sequence[tuple[str, tuple[Any, ...]]]
) -> list[Any] | None:
    """Run ``commands`` in one pipeline; per-command errors come back as exception objects.
    ``None`` = Redis could not be reached (connection error, timeout)."""
    if not commands:
        return []
    try:
        async with redis.pipeline(transaction=False) as pipe:
            for name, args in commands:
                getattr(pipe, name)(*args)
            return list(await pipe.execute(raise_on_error=False))
    except (RedisError, OSError):
        return None


def _lost(readings: RedisReadings, count: int) -> list[Any]:
    """The connection dropped mid-way: mark it and fail every value of this round."""
    readings.reachable = False
    readings.failures.add(UNREACHABLE)
    return [ConnectionError(UNREACHABLE)] * count


def _window_members(result: Any) -> list[str] | None:
    if not _ok(result):
        return None
    return [str(member) for member in result or []]


async def read_redis(redis: Redis, *, live_event: int | None) -> RedisReadings:
    readings = RedisReadings()
    bucket = stats_bucket()
    buckets = [bucket - i for i in range(HIT_RATE_WINDOW_SEC // STATS_BUCKET_SEC)]

    # Round 1: everything that needs no other value.
    first: list[tuple[str, tuple[Any, ...]]] = [
        ("time", ()),
        ("pttl", (CACHE_OFF_KEY,)),
        ("get", (ai_budget_key(service_date()),)),
    ]
    for stream, _group in QUEUES:
        first.append(("xinfo_groups", (stream,)))
        first.append(("xlen", (dlq_stream(stream),)))
    first.extend(("hmget", (stats_key(b), "hit", "miss")) for b in buckets)
    results = await _execute(redis, first)
    if results is None:
        return unreachable_readings()
    redis_time, pttl, budget = results[0], results[1], results[2]

    if _ok(pttl):
        readings.cache_off_pttl_ms = int(pttl)
    else:
        readings.failures.add("cache_off")
    if _ok(budget):
        readings.tokens_today = _int(budget)
    else:
        readings.failures.add("tokens_today")

    for index, (stream, group) in enumerate(QUEUES):
        groups, dlq = results[3 + 2 * index], results[4 + 2 * index]
        pending: int | None
        if _ok(groups):
            pending = group_backlog(groups or [], group)
        elif is_missing_stream(groups):
            pending = 0
        else:
            pending = None
            readings.failures.add(f"queue:{stream}")
        dlq_len: int | None = _int(dlq) if _ok(dlq) else None
        if dlq_len is None:
            readings.failures.add(f"dlq:{stream}")
        readings.queues.append(QueueReading(stream=stream, pending=pending, dlq=dlq_len))

    stats = results[3 + 2 * len(QUEUES) :]
    if all(_ok(s) for s in stats):
        readings.cache_hits = sum(_int(s[0]) for s in stats)
        readings.cache_misses = sum(_int(s[1]) for s in stats)
    else:
        readings.failures.add("cache_stats")

    # Round 2: servers seen in the last 10 s (Redis TIME = one clock for every server).
    if _ok(redis_time):
        seconds, micros = redis_time
        now_ms = int(seconds) * 1000 + int(micros) // 1000
    else:
        now_ms = int(time.time() * 1000)
    cutoff = now_ms - PRESENCE_WINDOW_MS
    second: list[tuple[str, tuple[Any, ...]]] = [
        ("zrangebyscore", (PRESENCE_INSTANCES_KEY, cutoff, "+inf"))
    ]
    if live_event is not None:
        second.append(("zrangebyscore", (gb_instances_key(live_event), cutoff, "+inf")))
    members = await _execute(redis, second)
    if members is None:  # lost the connection after round 1: round 3 is not sent
        members = _lost(readings, len(second))
    campus_members = _window_members(members[0])
    gb_members = _window_members(members[1]) if live_event is not None else []

    # Round 3: the per-server hashes.
    third: list[tuple[str, tuple[Any, ...]]] = []
    for member in campus_members or []:
        third.append(("hget", (presence_inst_key(member), PRESENCE_TOTAL_FIELD)))
    for member in gb_members or []:
        third.append(
            ("hmget", (gb_stats_key(live_event or 0, member), "online", "answers_per_sec"))
        )
    hashes = await _execute(redis, third)
    if hashes is None:
        hashes = _lost(readings, len(third))
    campus_hashes = hashes[: len(campus_members or [])]
    gb_hashes = hashes[len(campus_members or []) :]

    if campus_members is not None and all(_ok(h) for h in campus_hashes):
        readings.campus_online = sum(_int(h) for h in campus_hashes)
    else:
        readings.failures.add("campus_online")
    if live_event is not None:
        if gb_members is not None and all(_ok(h) for h in gb_hashes):
            readings.gb_online = sum(_int(h[0]) for h in gb_hashes)
            readings.gb_answers_per_sec = sum(_float(h[1]) for h in gb_hashes)
        else:
            readings.failures.add("golden_bell")
    return readings

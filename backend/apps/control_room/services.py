"""Control room (S24, F-CTRL · F1317 · D64).

``GET /control-room/metrics`` is public and computed from Redis (plus the live Golden
Bell event id from the DB). One computed copy is shared by every server for
``METRICS_CACHE_TTL_SEC`` seconds. A toggle bumps ``control:metrics_gen``; a poll stores
its result only if the generation is unchanged (Lua compare-and-set), so a slow poll that
read the switch before a toggle cannot put the old ``cache.enabled`` back.

Prometheus is not connected (``source = "redis_only"``). Values Redis cannot give are
``null``; a reading that fails is logged once per outage and also reported as ``null``.
"""

from __future__ import annotations

import json
import logging
import secrets
import time
from datetime import timedelta
from typing import Any

from django.conf import settings
from redis.exceptions import RedisError

from apps.common.cache import cache_off_key
from apps.common.exceptions import ErrorCode, Forbidden
from apps.common.metrics import read_cache_hit_rate, read_http_summary
from apps.common.redis import get_redis, rkey
from apps.common.time import utc_now

logger = logging.getLogger(__name__)

METRICS_CACHE_TTL_SEC = 5
METRICS_STALE_TTL_SEC = 30
METRICS_LOCK_TTL_MS = 2000
METRICS_LOCK_WAIT_SEC = 0.05
PRESENCE_WINDOW_MS = 10_000
CELERY_PING_TIMEOUT_SEC = 0.5
# Cold start / right after cache toggle has no stale copy: wait longer than
# CELERY_PING_TIMEOUT_SEC + 0.3 s (0.9 s total) so concurrent polls reuse the lock holder's copy.
METRICS_LOCK_WAIT_ATTEMPTS = 18
CELERY_QUEUE = "celery"
# Celery tasks that may write ``dlq:{task}`` (record_dlq). DLQ lengths are read by name:
# no KEYS / SCAN on the shared Redis.
DLQ_TASKS: tuple[str, ...] = (
    "accounts.send_email",
    "accounts.dispatch_auth_email",
    "goldenbell.finalize_event",
    "lounge.flush_view_counts",
)

# KEYS: metrics cache, stale copy, generation.
# ARGV: generation read before computing, JSON, fresh TTL, stale TTL.
_STORE_IF_SAME_GEN = """
local gen = redis.call('GET', KEYS[3]) or ''
if gen ~= ARGV[1] then
  return 0
end
redis.call('SET', KEYS[1], ARGV[2], 'EX', ARGV[3])
redis.call('SET', KEYS[2], ARGV[2], 'EX', ARGV[4])
return 1
"""

# KEYS: metrics lock. ARGV: lock token.
_RELEASE_LOCK = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""


def metrics_cache_key() -> str:
    return rkey("control", "metrics")


def metrics_stale_key() -> str:
    return rkey("control", "metrics_stale")


def metrics_gen_key() -> str:
    return rkey("control", "metrics_gen")


def metrics_lock_key() -> str:
    return rkey("control", "metrics_lock")


class _FailureLog:
    """Warn once per failing source; log again once it recovers."""

    def __init__(self) -> None:
        self.active: set[str] = set()

    def update(self, failures: set[str]) -> None:
        for cause in sorted(failures - self.active):
            logger.warning("control room metrics: %s unavailable; reporting null", cause)
        for cause in sorted(self.active - failures):
            logger.info("control room metrics: %s recovered", cause)
        self.active = set(failures)


_failure_log = _FailureLog()


# --- sources -------------------------------------------------------------------------------


def _live_event_id() -> int | None:
    from apps.goldenbell.models import GbEvent, GbEventStatus

    return (
        GbEvent.objects.filter(status=GbEventStatus.LIVE)
        .order_by("-id")
        .values_list("id", flat=True)
        .first()
    )


def _redis_now_ms(client: Any) -> int:
    sec, usec = client.time()
    return int(sec) * 1000 + int(usec) // 1000


def _campus_online(client: Any, now_ms: int) -> int:
    from apps.campus.presence import presence_inst_key, presence_instances_key, sum_presence_hashes

    instances = client.zrangebyscore(presence_instances_key(), now_ms - PRESENCE_WINDOW_MS, "+inf")
    if not instances:
        return 0
    pipe = client.pipeline(transaction=False)
    for instance in instances:
        pipe.hgetall(presence_inst_key(instance))
    _, total = sum_presence_hashes(pipe.execute())
    return total


def _golden_bell(client: Any, event_id: int, now_ms: int) -> dict[str, Any]:
    from apps.goldenbell.redis_lua import GbKeys, sum_instance_stats

    keys = GbKeys(event_id)
    instances = client.zrangebyscore(keys.instances, now_ms - PRESENCE_WINDOW_MS, "+inf")
    pipe = client.pipeline(transaction=False)
    for instance in instances:
        pipe.hgetall(keys.stats(instance))
    stats = sum_instance_stats(pipe.execute() if instances else [])
    return {
        "live_event_id": event_id,
        "online": stats["online"],
        "answers_per_sec": stats["answers_per_sec"],
        "servers": len(instances),
    }


def _celery_workers() -> int:
    from config.celery import app as celery_app

    replies = celery_app.control.ping(timeout=CELERY_PING_TIMEOUT_SEC) or []
    return len(replies)


def _queues(client: Any) -> dict[str, Any]:
    pipe = client.pipeline(transaction=False)
    for task in DLQ_TASKS:
        pipe.llen(rkey("dlq", task))
    dlq_lengths = pipe.execute()
    # Celery's own broker list: not an app key, so it is read as-is (no rkey prefix) on the
    # broker connection, which may differ from REDIS_URL.
    pending = get_redis(settings.CELERY_BROKER_URL).llen(CELERY_QUEUE)
    return {
        "pending": int(pending),
        "dlq": {task: int(n) for task, n in zip(DLQ_TASKS, dlq_lengths, strict=True) if n},
        "dlq_total": int(sum(dlq_lengths)),
    }


def _ai_tokens_today(client: Any) -> int:
    from apps.assistant.guards import ai_budget_key

    return int(client.get(ai_budget_key()) or 0)


# --- metrics -------------------------------------------------------------------------------


def compute_metrics(client: Any, *, redis_ok: bool = True) -> dict[str, Any]:
    """Read every source. With ``redis_ok=False`` Redis sources are skipped (null)."""
    failures: set[str] = set() if redis_ok else {"redis"}
    now = time.time()
    generated_at = utc_now()

    def attempt(name: str, fn: Any, default: Any = None, *, uses_redis: bool = True) -> Any:
        if uses_redis and not redis_ok:
            return default
        try:
            return fn()
        except Exception as exc:  # each source is optional; one failure never breaks S24
            if not isinstance(exc, (RedisError, OSError)):
                logger.debug("control room metrics source %s failed", name, exc_info=True)
            failures.add(name)
            return default

    now_ms = attempt("redis_time", lambda: _redis_now_ms(client), int(now * 1000))
    http = attempt("http", lambda: read_http_summary(client, now))
    hit_rate = attempt("cache_hit_rate", lambda: read_cache_hit_rate(client, now))
    cache_off_ttl = attempt("cache_switch", lambda: client.pttl(cache_off_key()))
    live_event = attempt("golden_bell_event", _live_event_id, uses_redis=False)
    golden_bell = (
        attempt("golden_bell", lambda: _golden_bell(client, live_event, now_ms))
        if live_event is not None
        else None
    )
    campus = attempt("campus_presence", lambda: _campus_online(client, now_ms))
    # Celery uses the same Redis broker: skip ping when Redis is down (M1).
    workers = attempt("celery_workers", _celery_workers)
    queues = attempt("queues", lambda: _queues(client))
    tokens_today = attempt("ai_budget", lambda: _ai_tokens_today(client))
    _failure_log.update(failures)

    cache_off = cache_off_ttl is not None and cache_off_ttl != -2
    disabled_until = None
    if cache_off and cache_off_ttl > 0:
        disabled_until = generated_at + timedelta(milliseconds=cache_off_ttl)

    return {
        "generated_at": generated_at,
        "source": "redis_only",
        "servers": {
            "asgi": http.instances if http else None,
            "celery_workers": workers,
        },
        "traffic": {
            "window_sec": 60,
            "requests": http.requests if http else None,
            "rps": http.rps if http else None,
            "p95_ms": http.p95_ms if http else None,
            "error_rate": http.error_rate if http else None,
        },
        "realtime": {
            "campus_online": campus,
            "golden_bell_online": golden_bell["online"] if golden_bell else None,
        },
        "cache": {
            "enabled": None if cache_off_ttl is None else not cache_off,
            "disabled_until": disabled_until,
            "hit_rate": hit_rate,
            "toggle_available": bool(getattr(settings, "CONTROL_ROOM_DEMO", False)),
        },
        "ai": {
            "mode": str(settings.LLM_MODE),
            "tokens_today": tokens_today,
            "budget_tokens": getattr(settings, "AI_DAILY_BUDGET_TOKENS", None),
        },
        "queues": queues,
        "golden_bell": golden_bell
        or {"live_event_id": None, "online": None, "answers_per_sec": None, "servers": None},
    }


def _parse_cached_json(raw: Any) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _store_metrics(client: Any, *, generation: Any, data: dict[str, Any]) -> None:
    try:
        client.eval(
            _STORE_IF_SAME_GEN,
            3,
            metrics_cache_key(),
            metrics_stale_key(),
            metrics_gen_key(),
            generation or "",
            json.dumps(data, ensure_ascii=False),
            str(METRICS_CACHE_TTL_SEC),
            str(METRICS_STALE_TTL_SEC),
        )
    except (RedisError, OSError):
        pass


def _release_lock(client: Any, token: str) -> None:
    try:
        client.eval(_RELEASE_LOCK, 1, metrics_lock_key(), token)
    except (RedisError, OSError):
        pass


def get_metrics(*, serialize: Any) -> dict[str, Any]:
    """Return the shared 5-second copy, computing and storing it on a miss.

    ``serialize`` turns the computed dict into the JSON-ready response shape; the cached
    copy is that serialized shape. Only the caller that acquires
    ``SET control:metrics_lock NX PX 2000`` recomputes on expiry; concurrent callers
    receive the stale copy immediately (or wait briefly when cold / after a toggle).
    """
    client = get_redis()
    try:
        raw, stale_raw, generation = client.mget(
            metrics_cache_key(),
            metrics_stale_key(),
            metrics_gen_key(),
        )
        redis_ok = True
    except (RedisError, OSError):
        # Redis is down: one failed read per poll, nothing else is sent to Redis.
        raw, stale_raw, generation, redis_ok = None, None, None, False

    fresh = _parse_cached_json(raw)
    if fresh is not None:
        return fresh

    if not redis_ok:
        return serialize(compute_metrics(client, redis_ok=False))

    stale = _parse_cached_json(stale_raw)
    lock_token = secrets.token_hex(8)
    try:
        acquired = bool(client.set(metrics_lock_key(), lock_token, nx=True, px=METRICS_LOCK_TTL_MS))
    except (RedisError, OSError):
        if stale is not None:
            return stale
        return serialize(compute_metrics(client, redis_ok=False))

    if acquired:
        try:
            data = serialize(compute_metrics(client, redis_ok=True))
            _store_metrics(client, generation=generation, data=data)
            return data
        finally:
            _release_lock(client, lock_token)

    if stale is not None:
        return stale

    for _ in range(METRICS_LOCK_WAIT_ATTEMPTS):
        time.sleep(METRICS_LOCK_WAIT_SEC)
        try:
            refreshed = client.get(metrics_cache_key())
        except (RedisError, OSError):
            redis_ok = False
            break
        parsed = _parse_cached_json(refreshed)
        if parsed is not None:
            return parsed

    data = serialize(compute_metrics(client, redis_ok=redis_ok))
    if redis_ok:
        _store_metrics(client, generation=generation, data=data)
    return data


# --- cache toggle --------------------------------------------------------------------------


def ensure_demo_enabled() -> None:
    if not getattr(settings, "CONTROL_ROOM_DEMO", False):
        raise Forbidden(
            code=ErrorCode.FORBIDDEN,
            message="시연 환경에서만 캐시를 끌 수 있어요.",
            details={"reason": "demo_only"},
        )


def toggle_cache(
    *,
    enabled: bool,
    duration_sec: int,
    user_id: int | None = None,
) -> dict[str, Any]:
    changed_at = utc_now()
    pipe = get_redis().pipeline(transaction=True)
    if enabled:
        pipe.delete(cache_off_key())
    else:
        pipe.set(cache_off_key(), changed_at.isoformat(), ex=duration_sec)
    pipe.delete(metrics_cache_key())
    pipe.delete(metrics_stale_key())
    pipe.incr(metrics_gen_key())  # a poll computing right now must not store its result
    pipe.execute()
    if enabled:
        logger.info("control room cache on (user_id=%s)", user_id)
    else:
        logger.info("control room cache off (user_id=%s, duration_sec=%s)", user_id, duration_sec)
    return {
        "enabled": enabled,
        "disabled_until": None if enabled else changed_at + timedelta(seconds=duration_sec),
        "changed_at": changed_at,
    }

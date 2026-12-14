"""Lightweight Redis request/cache metrics for the control room (F-CTRL, S24 · D64).

Every API request (except health checks, the schema and the control-room poll itself)
adds one pipeline to the current 10-second window:

- ``metrics:http:{window}`` (Hash): ``n`` requests, ``e5xx`` server errors and latency
  histogram fields ``le:{ms}`` (fixed buckets, last one ``le:inf``)
- ``metrics:inst:{window}`` (Set): ASGI/WSGI process ids that served a request

``apps.common.cache`` adds ``hit`` / ``miss`` / ``bypass`` to ``metrics:cache:{window}``.
Windows expire after ``WINDOW_TTL_SEC``. Readers sum the last ``SUMMARY_WINDOWS``
*completed* windows. Recording never fails a request: Redis errors are logged once and
recording pauses for ``REDIS_BYPASS_SEC`` seconds.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass
from threading import Lock
from typing import Any

from django.conf import settings
from redis.exceptions import RedisError

from apps.common.redis import get_async_redis, get_redis, rkey

logger = logging.getLogger(__name__)

WINDOW_SEC = 10
WINDOW_TTL_SEC = 180
SUMMARY_WINDOWS = 6  # 60 seconds of completed windows
REDIS_BYPASS_SEC = 5.0
LATENCY_BUCKETS_MS: tuple[int, ...] = (
    5,
    10,
    25,
    50,
    100,
    150,
    200,
    300,
    500,
    750,
    1000,
    2000,
    5000,
    10000,
)
INF_BUCKET = "le:inf"
CACHE_EVENTS = frozenset({"hit", "miss", "bypass"})

_EXCLUDED_PATHS = frozenset(
    {
        "/api/v1/health",
        "/api/v1/health/ready",
        "/api/v1/control-room/metrics",
    }
)
_EXCLUDED_PREFIXES = ("/api/schema", "/api/docs")

_monotonic = time.monotonic
_state_lock = Lock()
_failing = False
_bypass_until = 0.0


# --- keys ----------------------------------------------------------------------------------


def window_of(epoch_sec: float) -> int:
    return int(epoch_sec // WINDOW_SEC) * WINDOW_SEC


def http_key(window: int) -> str:
    return rkey("metrics", "http", window)


def inst_key(window: int) -> str:
    return rkey("metrics", "inst", window)


def cache_key(window: int) -> str:
    return rkey("metrics", "cache", window)


def bucket_field(latency_ms: float) -> str:
    for bound in LATENCY_BUCKETS_MS:
        if latency_ms <= bound:
            return f"le:{bound}"
    return INF_BUCKET


# --- recording -----------------------------------------------------------------------------


def _enabled() -> bool:
    return bool(getattr(settings, "REQUEST_METRICS_ENABLED", True))


def should_record(path: str) -> bool:
    if not _enabled() or not path.startswith("/api/"):
        return False
    if path in _EXCLUDED_PATHS:
        return False
    return not path.startswith(_EXCLUDED_PREFIXES)


def _mark_failed(exc: Exception) -> None:
    global _failing, _bypass_until
    with _state_lock:
        _bypass_until = _monotonic() + REDIS_BYPASS_SEC
        if not _failing:
            _failing = True
            logger.warning(
                "request metrics redis unavailable (%s); pausing for %.0fs",
                type(exc).__name__,
                REDIS_BYPASS_SEC,
            )


def _mark_ok() -> None:
    global _failing
    with _state_lock:
        if _failing:
            _failing = False
            logger.info("request metrics redis recovered")


def _paused() -> bool:
    with _state_lock:
        return _monotonic() < _bypass_until


def reset_metrics_state_for_tests() -> None:
    global _failing, _bypass_until
    with _state_lock:
        _failing = False
        _bypass_until = 0.0


def _instance_id() -> str:
    from apps.common.ws.runtime import ws_runtime

    return ws_runtime.instance_id


def _queue_http(pipe: Any, *, status_code: int, latency_ms: float, now: float) -> None:
    window = window_of(now)
    key = http_key(window)
    pipe.hincrby(key, "n", 1)
    if status_code >= 500:
        pipe.hincrby(key, "e5xx", 1)
    pipe.hincrby(key, bucket_field(latency_ms), 1)
    pipe.expire(key, WINDOW_TTL_SEC)
    pipe.sadd(inst_key(window), _instance_id())
    pipe.expire(inst_key(window), WINDOW_TTL_SEC)


def record_http(path: str, status_code: int, latency_ms: float) -> None:
    if not should_record(path) or _paused():
        return
    try:
        pipe = get_redis().pipeline(transaction=False)
        _queue_http(pipe, status_code=status_code, latency_ms=latency_ms, now=time.time())
        pipe.execute()
        _mark_ok()
    except (RedisError, OSError) as exc:
        _mark_failed(exc)


async def arecord_http(path: str, status_code: int, latency_ms: float) -> None:
    if not should_record(path) or _paused():
        return
    try:
        pipe = get_async_redis().pipeline(transaction=False)
        _queue_http(pipe, status_code=status_code, latency_ms=latency_ms, now=time.time())
        await pipe.execute()
        _mark_ok()
    except (RedisError, OSError) as exc:
        _mark_failed(exc)


def record_cache(event: str, client: Any | None = None) -> None:
    """Count a public-cache ``hit`` / ``miss`` / ``bypass`` (cache-off) in the current window."""
    if event not in CACHE_EVENTS or not _enabled() or _paused():
        return
    try:
        target = client or get_redis()
        key = cache_key(window_of(time.time()))
        pipe = target.pipeline(transaction=False)
        pipe.hincrby(key, event, 1)
        pipe.expire(key, WINDOW_TTL_SEC)
        pipe.execute()
    except (RedisError, OSError) as exc:
        _mark_failed(exc)


# --- reading -------------------------------------------------------------------------------


def completed_windows(now: float, count: int = SUMMARY_WINDOWS) -> list[int]:
    current = window_of(now)
    return [current - WINDOW_SEC * i for i in range(1, count + 1)]


def _to_int(raw: Any) -> int:
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return 0


@dataclass(frozen=True)
class HttpSummary:
    requests: int
    rps: float
    p95_ms: int | None
    error_rate: float | None
    instances: int


def p95_from_histogram(buckets: dict[str, int]) -> int | None:
    total = sum(buckets.values())
    if total == 0:
        return None
    threshold = 0.95 * total
    running = 0
    for bound in LATENCY_BUCKETS_MS:
        running += buckets.get(f"le:{bound}", 0)
        if running >= threshold:
            return bound
    return LATENCY_BUCKETS_MS[-1]


def summarize_http(
    hashes: Iterable[dict[str, Any]], instance_sets: Iterable[Iterable[str]]
) -> HttpSummary:
    requests = 0
    errors = 0
    buckets: dict[str, int] = {}
    for values in hashes:
        if not values:
            continue
        requests += _to_int(values.get("n"))
        errors += _to_int(values.get("e5xx"))
        for field, raw in values.items():
            if field.startswith("le:"):
                buckets[field] = buckets.get(field, 0) + _to_int(raw)
    instances: set[str] = set()
    for members in instance_sets:
        instances.update(members or ())
    span = WINDOW_SEC * SUMMARY_WINDOWS
    return HttpSummary(
        requests=requests,
        rps=round(requests / span, 2),
        p95_ms=p95_from_histogram(buckets),
        error_rate=round(errors / requests, 4) if requests else None,
        instances=len(instances),
    )


def read_http_summary(client: Any, now: float) -> HttpSummary:
    windows = completed_windows(now)
    pipe = client.pipeline(transaction=False)
    for window in windows:
        pipe.hgetall(http_key(window))
    # instances: the window in progress and the last completed one (≈ last 10~20 s)
    current = window_of(now)
    pipe.smembers(inst_key(current))
    pipe.smembers(inst_key(current - WINDOW_SEC))
    results = pipe.execute()
    hashes = results[: len(windows)]
    return summarize_http(hashes, results[len(windows) :])


def read_cache_hit_rate(client: Any, now: float) -> float | None:
    pipe = client.pipeline(transaction=False)
    for window in completed_windows(now):
        pipe.hgetall(cache_key(window))
    hit = miss = bypass = 0
    for values in pipe.execute():
        hit += _to_int((values or {}).get("hit"))
        miss += _to_int((values or {}).get("miss"))
        bypass += _to_int((values or {}).get("bypass"))
    total = hit + miss + bypass
    return round(hit / total, 4) if total else None

"""Lightweight Redis request/cache metrics for the control room (F-CTRL, S24 · D64).

Every API request records into the current 10-second window with one Redis pipeline:

- ``metrics:http:{window}`` (Hash): ``n`` requests, ``e5xx`` server errors and latency
  histogram fields ``le:{ms}`` (fixed buckets, last one ``le:inf``) — skipped on excluded
  paths (health checks, schema/docs and the control-room poll itself). Requests the client
  cancelled (499) count in ``n`` only: their duration is when the client gave up, not how
  long we take to answer, so it would blur p95
- ``metrics:inst:{window}`` (Set): ASGI/WSGI process ids that served an API request
  (including excluded ``/api/`` paths so an idle server serving S24 still reports itself)

``apps.common.cache`` adds ``hit`` / ``miss`` / ``bypass`` to ``metrics:cache:{window}``.
Windows expire after ``WINDOW_TTL_SEC``. Readers sum the last ``SUMMARY_WINDOWS``
*completed* windows. Recording uses a dedicated short-timeout Redis pool and never fails
a request: Redis errors are logged once, recording pauses for ``REDIS_BYPASS_SEC`` seconds,
and only one thread probes recovery when the pause expires.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass
from queue import Empty, LifoQueue
from threading import Lock
from typing import Any

import redis
from django.conf import settings
from redis.exceptions import RedisError

from apps.common.redis import rkey

logger = logging.getLogger(__name__)

WINDOW_SEC = 10
WINDOW_TTL_SEC = 180
CLIENT_CLOSED_STATUS = 499  # client disconnected before a response (nginx convention)
SUMMARY_WINDOWS = 6  # 60 seconds of completed windows
REDIS_BYPASS_SEC = 5.0
METRICS_REDIS_CONNECT_TIMEOUT_SEC = 1.0
METRICS_REDIS_SOCKET_TIMEOUT_SEC = 0.2
METRICS_REDIS_MAX_CONNECTIONS = 16
METRICS_REDIS_POOL_TIMEOUT_SEC = 0.05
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

HEALTH_PATHS = frozenset({"/api/v1/health", "/api/v1/health/ready"})
_EXCLUDED_PATHS = HEALTH_PATHS | frozenset({"/api/v1/control-room/metrics"})
_EXCLUDED_PREFIXES = ("/api/schema", "/api/docs")

_monotonic = time.monotonic
_state_lock = Lock()
_failing = False
_bypass_until = 0.0

_client_lock = Lock()
_metrics_clients: dict[str, redis.Redis] = {}


class _PoolExhaustedError(RedisError):
    """Raised when the bounded metrics Redis pool is full (not a Redis outage)."""


class _MetricsPoolQueue(LifoQueue):  # type: ignore[type-arg]
    def get(self, block: bool = True, timeout: float | None = None) -> Any:
        try:
            return super().get(block=block, timeout=timeout)
        except Empty as exc:
            raise _PoolExhaustedError("metrics redis connection pool exhausted") from exc


def _get_metrics_redis() -> redis.Redis:
    """Return a dedicated bounded, short-timeout Redis client pool for metrics writes."""
    target_url = settings.REDIS_URL.strip()
    with _client_lock:
        client = _metrics_clients.get(target_url)
        if client is None:
            pool = redis.BlockingConnectionPool.from_url(
                target_url,
                max_connections=METRICS_REDIS_MAX_CONNECTIONS,
                timeout=METRICS_REDIS_POOL_TIMEOUT_SEC,
                queue_class=_MetricsPoolQueue,
                socket_connect_timeout=METRICS_REDIS_CONNECT_TIMEOUT_SEC,
                socket_timeout=METRICS_REDIS_SOCKET_TIMEOUT_SEC,
                decode_responses=True,
            )
            client = redis.Redis(connection_pool=pool)
            _metrics_clients[target_url] = client
        return client


def close_metrics_redis() -> None:
    """Close and clear all cached metrics Redis clients."""
    with _client_lock:
        for client in _metrics_clients.values():
            client.close()
        _metrics_clients.clear()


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


def _should_record_instance(path: str) -> bool:
    return _enabled() and path.startswith("/api/")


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
    global _failing, _bypass_until
    with _state_lock:
        if _failing:
            _failing = False
            _bypass_until = 0.0
            logger.info("request metrics redis recovered")


def _begin_attempt() -> bool:
    """Return True if this caller may talk to Redis.

    While in failure state, advances ``_bypass_until`` *before* the attempt so only a
    single thread probes recovery while Redis may still be unresponsive.
    """
    global _bypass_until
    with _state_lock:
        now = _monotonic()
        if now < _bypass_until:
            return False
        if _failing:
            _bypass_until = now + REDIS_BYPASS_SEC
        return True


def reset_metrics_state_for_tests() -> None:
    global _failing, _bypass_until
    with _state_lock:
        _failing = False
        _bypass_until = 0.0


def _instance_id() -> str:
    from apps.common.ws.runtime import ws_runtime

    return ws_runtime.instance_id


def _queue_instance(pipe: Any, *, now: float) -> None:
    window = window_of(now)
    key = inst_key(window)
    pipe.sadd(key, _instance_id())
    pipe.expire(key, WINDOW_TTL_SEC)


def _queue_http(pipe: Any, *, status_code: int, latency_ms: float, now: float) -> None:
    window = window_of(now)
    key = http_key(window)
    pipe.hincrby(key, "n", 1)
    if status_code >= 500:
        pipe.hincrby(key, "e5xx", 1)
    if status_code != CLIENT_CLOSED_STATUS:
        pipe.hincrby(key, bucket_field(latency_ms), 1)
    pipe.expire(key, WINDOW_TTL_SEC)
    _queue_instance(pipe, now=now)


def record_http(path: str, status_code: int, latency_ms: float) -> None:
    record_traffic = should_record(path)
    if not record_traffic and not _should_record_instance(path):
        return
    if not _begin_attempt():
        return
    try:
        pipe = _get_metrics_redis().pipeline(transaction=False)
        now = time.time()
        if record_traffic:
            _queue_http(pipe, status_code=status_code, latency_ms=latency_ms, now=now)
        else:
            _queue_instance(pipe, now=now)
        pipe.execute()
        _mark_ok()
    except _PoolExhaustedError:
        # Bounded pool full under burst load: drop this sample without tripping outage pause.
        return
    except (RedisError, OSError) as exc:
        _mark_failed(exc)


def record_cache(event: str, client: Any | None = None) -> None:
    """Count a public-cache ``hit`` / ``miss`` / ``bypass`` (cache-off) in the current window."""
    if event not in CACHE_EVENTS or not _enabled() or not _begin_attempt():
        return
    try:
        target = client or _get_metrics_redis()
        key = cache_key(window_of(time.time()))
        pipe = target.pipeline(transaction=False)
        pipe.hincrby(key, event, 1)
        pipe.expire(key, WINDOW_TTL_SEC)
        pipe.execute()
        _mark_ok()
    except _PoolExhaustedError:
        return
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
    """Return the upper bound (ms) of the p95 latency bucket.

    When p95 falls in the overflow ``le:inf`` bucket (> 10000 ms), returns
    ``LATENCY_BUCKETS_MS[-1]`` (10000) as a lower bound.
    """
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

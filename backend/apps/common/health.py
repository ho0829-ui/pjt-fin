from __future__ import annotations

import logging
import time
from threading import Lock

from django.db import connection

from apps.common.redis import get_redis

logger = logging.getLogger(__name__)

READY_CACHE_TTL_SECONDS = 2.0

_cache_lock = Lock()
_cached_failed: list[str] | None = None
_cached_expires_at: float = 0.0


def check_database() -> None:
    """Verify PostgreSQL connectivity using SELECT 1."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        row = cursor.fetchone()
    if row is None or row[0] != 1:
        raise RuntimeError("Database health check returned unexpected result")


def check_redis() -> None:
    """Verify Redis connectivity using PING on the pooled client."""
    client = get_redis()
    if not client.ping():
        raise RuntimeError("Redis ping returned False")


def clear_ready_cache() -> None:
    """Reset the in-process readiness cache (used by tests)."""
    global _cached_failed, _cached_expires_at
    with _cache_lock:
        _cached_failed = None
        _cached_expires_at = 0.0


def get_readiness_failures() -> list[str]:
    """Run DB & Redis readiness probes with a 2-second in-process cache."""
    global _cached_failed, _cached_expires_at

    now = time.monotonic()
    with _cache_lock:
        if _cached_failed is not None and now < _cached_expires_at:
            return list(_cached_failed)

    failed: list[str] = []
    for name, probe in (
        ("database", check_database),
        ("redis", check_redis),
    ):
        try:
            probe()
        except Exception:
            logger.exception("Readiness check failed for %s", name)
            failed.append(name)

    with _cache_lock:
        _cached_failed = list(failed)
        _cached_expires_at = time.monotonic() + READY_CACHE_TTL_SECONDS

    return failed

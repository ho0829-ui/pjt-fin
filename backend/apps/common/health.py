from __future__ import annotations

import redis
from django.conf import settings
from django.db import connection


def check_database() -> None:
    """Verify PostgreSQL connectivity using SELECT 1."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        row = cursor.fetchone()
    if row is None or row[0] != 1:
        raise RuntimeError("Database health check returned unexpected result")


def check_redis() -> None:
    """Verify Redis connectivity using PING."""
    redis_url = getattr(settings, "REDIS_HEALTH_URL", settings.REDIS_URL)
    client = redis.Redis.from_url(
        redis_url,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    try:
        if not client.ping():
            raise RuntimeError("Redis ping returned False")
    finally:
        client.close()

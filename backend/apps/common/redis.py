from __future__ import annotations

import asyncio
from threading import Lock
from weakref import WeakKeyDictionary

import redis
from django.conf import settings
from redis import asyncio as async_redis

_lock = Lock()
_clients: dict[str, redis.Redis] = {}
_async_clients: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, async_redis.Redis]] = (
    WeakKeyDictionary()
)


def get_redis(url: str | None = None) -> redis.Redis:
    """Return a shared, pooled sync Redis client for the given or configured REDIS_URL."""
    target_url = (url or settings.REDIS_URL).strip()
    with _lock:
        client = _clients.get(target_url)
        if client is None:
            client = redis.Redis.from_url(
                target_url,
                socket_connect_timeout=2,
                socket_timeout=2,
                decode_responses=True,
            )
            _clients[target_url] = client
        return client


def get_async_redis(url: str | None = None) -> async_redis.Redis:
    """Return a pooled async Redis client scoped to the current running event loop (D59)."""
    target_url = (url or settings.REDIS_URL).strip()
    loop = asyncio.get_running_loop()
    per_loop = _async_clients.get(loop)
    if per_loop is None:
        per_loop = {}
        _async_clients[loop] = per_loop
    client = per_loop.get(target_url)
    if client is None:
        pool = async_redis.BlockingConnectionPool.from_url(
            target_url,
            max_connections=64,
            timeout=5,
            socket_connect_timeout=2,
            socket_timeout=5,
            decode_responses=True,
        )
        client = async_redis.Redis(connection_pool=pool)
        per_loop[target_url] = client
    return client


async def close_async_redis() -> None:
    """Close and clear async Redis clients bound to the current running event loop."""
    loop = asyncio.get_running_loop()
    per_loop = _async_clients.pop(loop, None)
    if not per_loop:
        return
    for client in per_loop.values():
        await client.aclose()


def close_redis() -> None:
    """Close and clear all cached sync Redis clients."""
    with _lock:
        for client in _clients.values():
            client.close()
        _clients.clear()


def rkey(*parts: object) -> str:
    """Build a Redis key prefixed with settings.REDIS_KEY_PREFIX.

    All application code (including Lua KEYS) must construct Redis keys via rkey().
    """
    segments = [str(part) for part in parts if part is not None and str(part) != ""]
    if not segments:
        raise ValueError("rkey() requires at least one non-empty key segment.")
    prefix = getattr(settings, "REDIS_KEY_PREFIX", "")
    return f"{prefix}{':'.join(segments)}"


def delete_by_prefix(prefix: str, client: redis.Redis | None = None) -> int:
    """Delete only keys matching a non-empty prefix using SCAN + DEL (never FLUSHDB)."""
    if not prefix:
        raise ValueError("delete_by_prefix() requires a non-empty prefix.")
    conn = client or get_redis()
    deleted = 0
    batch: list[str] = []
    for key in conn.scan_iter(match=f"{prefix}*", count=200):
        batch.append(key)
        if len(batch) >= 200:
            deleted += int(conn.delete(*batch))
            batch.clear()
    if batch:
        deleted += int(conn.delete(*batch))
    return deleted

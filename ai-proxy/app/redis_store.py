"""Async Redis client and key builder matching Django apps.common.redis.rkey (D61)."""

from __future__ import annotations

import asyncio
from weakref import WeakKeyDictionary

from redis import asyncio as async_redis

from app.config import Settings, get_settings

_async_clients: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, async_redis.Redis]] = (
    WeakKeyDictionary()
)


def rkey(*parts: object, prefix: str | None = None) -> str:
    """Build a Redis key identical to Django's ``apps.common.redis.rkey(*parts)``.

    Rule: filter out ``None`` and empty string segments, join with ``':'``, and prepend
    ``REDIS_KEY_PREFIX`` verbatim.
    """
    segments = [str(part) for part in parts if part is not None and str(part) != ""]
    if not segments:
        raise ValueError("rkey() requires at least one non-empty key segment.")
    resolved_prefix = get_settings().redis_key_prefix if prefix is None else prefix
    return f"{resolved_prefix}{':'.join(segments)}"


def get_async_redis(settings: Settings | None = None) -> async_redis.Redis:
    """Return a pooled async Redis client scoped to the current running event loop."""
    cfg = settings if settings is not None else get_settings()
    target_url = cfg.redis_url.strip()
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


async def delete_by_prefix(prefix: str, client: async_redis.Redis | None = None) -> int:
    """Delete only keys matching a non-empty prefix using SCAN + DEL (never FLUSHDB)."""
    if not prefix:
        raise ValueError("delete_by_prefix() requires a non-empty prefix.")
    conn = client if client is not None else get_async_redis()
    deleted = 0
    batch: list[str] = []
    async for key in conn.scan_iter(match=f"{prefix}*", count=200):
        batch.append(key)
        if len(batch) >= 200:
            deleted += int(await conn.delete(*batch))
            batch.clear()
    if batch:
        deleted += int(await conn.delete(*batch))
    return deleted

"""Campus presence aggregation across ASGI instances and building slug loader (D42, D60)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
import weakref
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import yaml
from channels.db import database_sync_to_async
from django.apps import apps as django_apps
from django.conf import settings

from apps.common.redis import get_async_redis, rkey
from apps.common.ws.protocol import encode_json_message
from apps.common.ws.runtime import ws_runtime

logger = logging.getLogger(__name__)

SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
TOTAL_FIELD = "_total"  # underscores cannot appear in valid building slugs
PRESENCE_WINDOW_MS = 10_000
TICK_INTERVAL_SEC = 1.0
REDIS_TICK_TIMEOUT_SEC = 0.8
BROADCAST_WAIT_BUDGET_SEC = 0.2
BUILDING_REFRESH_INTERVAL_SEC = 60.0
SLUG_RETRY_SEC = 5.0
SLUG_LOAD_TIMEOUT_SEC = 5.0

# KEYS[1] = presence:instances, KEYS[2] = presence:inst:{me}
# ARGV[1] = me, ARGV[2] = hash TTL ms, ARGV[3] = window ms, ARGV[4..] = field, value, ...
_PUBLISH_SCRIPT = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
redis.call('DEL', KEYS[2])
if #ARGV > 3 then
  redis.call('HSET', KEYS[2], unpack(ARGV, 4))
  redis.call('PEXPIRE', KEYS[2], ARGV[2])
end
redis.call('ZADD', KEYS[1], now, ARGV[1])
local cutoff = now - tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', '(' .. cutoff)
return redis.call('ZRANGEBYSCORE', KEYS[1], cutoff, '+inf')
"""

_SCRIPT_CACHE: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()
_last_slug_source: str | None = None

SlugLoader = Callable[[], Awaitable[Iterable[str]]]


def is_valid_slug(value: object) -> bool:
    return isinstance(value, str) and SLUG_PATTERN.fullmatch(value) is not None


def presence_instances_key() -> str:
    return rkey("presence", "instances")


def presence_inst_key(instance_id: str) -> str:
    return rkey("presence", "inst", instance_id)


def _get_publish_script(client: Any) -> Any:
    cached = _SCRIPT_CACHE.get(client)
    if cached is not None:
        return cached
    script = client.register_script(_PUBLISH_SCRIPT)
    with contextlib.suppress(TypeError):
        _SCRIPT_CACHE[client] = script
    return script


def _to_non_neg_int(raw: str | int | None) -> int:
    if raw is None:
        return 0
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return 0
    return max(0, val)


def sum_presence_hashes(hashes: Iterable[Mapping[str, Any]]) -> tuple[dict[str, int], int]:
    """Sum per-server presence hashes -> (counts excluding 0-count buildings, total)."""
    counts: Counter[str] = Counter()
    total = 0
    for mapping in hashes:
        if not mapping:
            continue
        for field, raw_val in mapping.items():
            val = _to_non_neg_int(raw_val)
            if val <= 0:
                continue
            if field == TOTAL_FIELD:
                total += val
            elif is_valid_slug(field):
                counts[field] += val
    return dict(counts), total


def _load_slugs_from_yaml(yaml_path: str | Path) -> list[str]:
    path = Path(yaml_path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("buildings"), list):
        raise ValueError(f"invalid buildings yaml structure: {path}")
    slugs: list[str] = []
    for entry in raw["buildings"]:
        if isinstance(entry, dict) and isinstance(entry.get("slug"), str):
            slugs.append(entry["slug"])
    return slugs


def _load_slugs_from_db(building_model: Any) -> list[str]:
    return list(building_model.objects.values_list("slug", flat=True))


def _record_slug_source(source: str, count: int) -> None:
    global _last_slug_source
    if _last_slug_source != source:
        _last_slug_source = source
        logger.info("campus building slugs source=%s count=%d", source, count)


def reset_slug_source_for_tests() -> None:
    global _last_slug_source
    _last_slug_source = None


async def default_slug_loader() -> list[str]:
    """Load valid building slugs from campus.Building (DB if non-empty) or YAML fallback (D62)."""
    try:
        building_model = django_apps.get_model("campus", "Building")
    except LookupError:
        building_model = None

    if building_model is not None:
        db_slugs = await database_sync_to_async(_load_slugs_from_db)(building_model)
        if db_slugs:
            _record_slug_source("db", len(db_slugs))
            return db_slugs
        source = "yaml:empty_db"
    else:
        source = "yaml:no_model"

    yaml_path = getattr(settings, "CAMPUS_BUILDINGS_YAML", "")
    if not yaml_path:
        raise FileNotFoundError("CAMPUS_BUILDINGS_YAML is not configured")
    yaml_slugs = await asyncio.to_thread(_load_slugs_from_yaml, yaml_path)
    _record_slug_source(source, len(yaml_slugs))
    return yaml_slugs


class BuildingSlugs:
    """Cached set of valid building slugs refreshed every 60s (5s retry while unloaded)."""

    def __init__(
        self,
        loader: SlugLoader | None = None,
        *,
        load_timeout_sec: float = SLUG_LOAD_TIMEOUT_SEC,
        retry_interval_sec: float = SLUG_RETRY_SEC,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.loader: SlugLoader = loader or default_slug_loader
        self._load_timeout_sec = load_timeout_sec
        self.retry_interval_sec = float(retry_interval_sec)
        self._clock = clock
        self._failing = False
        self._loading = False
        self._last_attempt_at: float | None = None
        self._initial_task: asyncio.Task[bool] | None = None
        self.slugs: frozenset[str] | None = None

    async def ensure_loaded(self) -> bool:
        """Start or retry background slug load without blocking connects.

        Per 04-api.md §3, before the first load succeeds all slugs resolve to ``None``
        (outside). At most one load task runs at a time; after a failed attempt, a new
        background load is started only after ``retry_interval_sec`` has elapsed.
        """
        if self.slugs is not None:
            return True
        if self._loading or (self._initial_task is not None and not self._initial_task.done()):
            return False
        now = self._clock()
        if (
            self._last_attempt_at is None
            or (now - self._last_attempt_at) >= self.retry_interval_sec
        ):
            self._last_attempt_at = now
            self._initial_task = asyncio.create_task(
                self.refresh(),
                name="campus-buildings-initial-load",
            )
        return False

    def resolve(self, slug: str | None) -> str | None:
        if slug is None or self.slugs is None:
            return None
        return slug if slug in self.slugs else None

    async def refresh(self) -> bool:
        if self._loading or (
            self._initial_task is not None
            and not self._initial_task.done()
            and self._initial_task is not asyncio.current_task()
        ):
            return False
        self._loading = True
        self._last_attempt_at = self._clock()
        try:
            loaded_raw = await asyncio.wait_for(self.loader(), timeout=self._load_timeout_sec)
            loaded = frozenset(slug for slug in loaded_raw if is_valid_slug(slug))
        except Exception as exc:
            self._last_attempt_at = self._clock()
            if not self._failing:
                logger.warning(
                    "campus building slugs refresh failed (%s); keeping %s",
                    type(exc).__name__,
                    "previous list" if self.slugs is not None else "all slugs as outside",
                )
            self._failing = True
            return False
        finally:
            self._loading = False

        if self._failing or self.slugs != loaded:
            logger.info("campus building slugs loaded: count=%d", len(loaded))
        self._failing = False
        self.slugs = loaded
        return True

    def reset(self) -> None:
        if self._initial_task is not None and not self._initial_task.done():
            self._initial_task.cancel()
        self._initial_task = None
        self._last_attempt_at = None
        self._loading = False
        self._failing = False
        self.slugs = None


class CampusPresence:
    """Process-local campus presence manager with 1s Redis aggregation loop (D42, D60)."""

    def __init__(
        self,
        *,
        instance_id: str | None = None,
        slugs: BuildingSlugs | None = None,
        window_ms: int = PRESENCE_WINDOW_MS,
        tick_interval_sec: float = TICK_INTERVAL_SEC,
        building_refresh_sec: float = BUILDING_REFRESH_INTERVAL_SEC,
        redis_timeout_sec: float = REDIS_TICK_TIMEOUT_SEC,
    ) -> None:
        self._explicit_instance_id = instance_id
        self.slugs: BuildingSlugs = slugs or BuildingSlugs()
        self.window_ms = int(window_ms)
        self.tick_interval_sec = float(tick_interval_sec)
        self.building_refresh_sec = float(building_refresh_sec)
        self.redis_timeout_sec = float(redis_timeout_sec)
        self._consumers: set[Any] = set()
        self._tick_task: asyncio.Task[None] | None = None
        self._refresh_task: asyncio.Task[None] | None = None
        self._redis_task: asyncio.Task[tuple[dict[str, int], int, int] | None] | None = None
        self._failing = False
        self.snapshot: str | None = None
        self.instances: int = 0

    @property
    def instance_id(self) -> str:
        return self._explicit_instance_id or ws_runtime.instance_id

    def count(self) -> int:
        return len(self._consumers)

    def local_fields(self) -> dict[str, int]:
        counts: Counter[str] = Counter()
        total = 0
        for consumer in list(self._consumers):
            if getattr(consumer, "closed", False):
                continue
            total += 1
            raw_building = getattr(consumer, "building", None)
            building = self.slugs.resolve(raw_building)
            if building is not None:
                counts[building] += 1
        return {TOTAL_FIELD: total, **counts}

    def local_message(self) -> str:
        counts, total = sum_presence_hashes([self.local_fields()])
        return encode_json_message({"type": "presence", "counts": counts, "total": total})

    def initial_message(self) -> str:
        return self.snapshot if self.snapshot is not None else self.local_message()

    async def register(self, consumer: Any) -> None:
        self._consumers.add(consumer)
        if self.slugs.slugs is None:
            await self.slugs.ensure_loaded()
        if self._tick_task is None or self._tick_task.done():
            self._tick_task = asyncio.create_task(self._tick_loop(), name="campus-presence-tick")
        if self._refresh_task is None or self._refresh_task.done():
            self._refresh_task = asyncio.create_task(
                self._refresh_loop(),
                name="campus-buildings-refresh",
            )

    async def unregister(self, consumer: Any) -> None:
        self._consumers.discard(consumer)
        if not self._consumers:
            self._stop_loops()
            self.snapshot = None
            self.instances = 0
            await self.remove_self()

    def _stop_loops(self) -> None:
        for attr in ("_tick_task", "_refresh_task", "_redis_task"):
            task = getattr(self, attr)
            setattr(self, attr, None)
            if task is not None and not task.done():
                task.cancel()

    async def _tick_loop(self) -> None:
        loop = asyncio.get_running_loop()
        next_at = loop.time()
        try:
            while self._consumers:
                next_at += self.tick_interval_sec
                delay = next_at - loop.time()
                if delay < 0:
                    next_at = loop.time()
                    delay = 0.0
                await asyncio.sleep(delay)
                if not self._consumers:
                    return
                await self.tick()
        except asyncio.CancelledError:
            return

    async def _refresh_loop(self) -> None:
        try:
            while self._consumers:
                interval = (
                    self.slugs.retry_interval_sec
                    if self.slugs.slugs is None
                    else self.building_refresh_sec
                )
                await asyncio.sleep(interval)
                if not self._consumers:
                    return
                await self.slugs.refresh()
        except asyncio.CancelledError:
            return

    async def publish_and_sum(self) -> tuple[dict[str, int], int, int]:
        """Write this instance's counts via Lua and sum all active instances within window_ms."""
        client = get_async_redis()
        script = _get_publish_script(client)
        fields = self.local_fields()
        args: list[str] = [
            self.instance_id,
            str(self.window_ms),
            str(self.window_ms),
        ]
        for field, value in fields.items():
            args.extend((field, str(value)))

        members = await script(
            keys=[presence_instances_key(), presence_inst_key(self.instance_id)],
            args=args,
        )
        if not members:
            return {}, 0, 0
        async with client.pipeline(transaction=False) as pipe:
            for member in members:
                pipe.hgetall(presence_inst_key(str(member)))
            hashes = await pipe.execute()
        counts, total = sum_presence_hashes(hashes)
        return counts, total, len(members)

    async def _sync_redis(self) -> tuple[dict[str, int], int, int] | None:
        """Run publish_and_sum bounded by redis_timeout_sec and update snapshot/failing state."""
        try:
            counts, total, servers = await asyncio.wait_for(
                self.publish_and_sum(),
                timeout=self.redis_timeout_sec,
            )
        except Exception as exc:
            if not self._failing:
                logger.warning(
                    "campus presence tick failed (%s); %s",
                    type(exc).__name__,
                    "resending last snapshot" if self.snapshot else "sending local counts",
                )
            self._failing = True
            return None

        if self._failing:
            logger.info("campus presence tick recovered")
        self._failing = False
        self.snapshot = encode_json_message({"type": "presence", "counts": counts, "total": total})
        self.instances = servers
        return counts, total, servers

    async def tick(self) -> tuple[dict[str, int], int, int] | None:
        """Execute one 1-second presence tick and broadcast to all connected campus clients.

        When driven by ``_tick_loop``, Redis aggregation runs in a bounded background task
        (``redis_timeout_sec``) and the broadcast waits at most ``BROADCAST_WAIT_BUDGET_SEC``
        so clients receive a ``presence`` frame every ~1s even during a Redis blackhole.
        """
        result: tuple[dict[str, int], int, int] | None = None
        if self._tick_task is not None and self._tick_task is asyncio.current_task():
            if self._redis_task is None or self._redis_task.done():
                self._redis_task = asyncio.create_task(
                    self._sync_redis(),
                    name="campus-presence-redis-sync",
                )
            wait_budget = min(BROADCAST_WAIT_BUDGET_SEC, max(0.05, self.tick_interval_sec * 0.25))
            done, _ = await asyncio.wait({self._redis_task}, timeout=wait_budget)
            if done:
                task = next(iter(done))
                if not task.cancelled() and task.exception() is None:
                    result = task.result()
        else:
            result = await self._sync_redis()

        payload_text = self.snapshot if self.snapshot is not None else self.local_message()
        await self._broadcast(payload_text)
        return result

    async def _broadcast(self, text: str) -> None:
        conns = [c for c in list(self._consumers) if not getattr(c, "closed", False)]
        if not conns:
            return
        await asyncio.gather(*(c.send_encoded(text) for c in conns), return_exceptions=True)

    async def remove_self(self) -> None:
        """Remove this instance's presence hash and ZSET entry immediately (empty or drain)."""
        try:
            client = get_async_redis()
            async with client.pipeline(transaction=True) as pipe:
                pipe.zrem(presence_instances_key(), self.instance_id)
                pipe.delete(presence_inst_key(self.instance_id))
                await asyncio.wait_for(pipe.execute(), timeout=self.redis_timeout_sec)
        except Exception as exc:
            logger.warning(
                "campus presence remove_self failed (%s)",
                type(exc).__name__,
            )

    def reset_for_tests(self) -> None:
        self._stop_loops()
        self._consumers.clear()
        self._failing = False
        self.snapshot = None
        self.instances = 0
        self.slugs.reset()
        reset_slug_source_for_tests()


campus_presence = CampusPresence()
ws_runtime.register_drain_hook(campus_presence.remove_self)

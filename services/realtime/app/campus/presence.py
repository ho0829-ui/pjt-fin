"""Campus presence counted per server and summed from Redis every tick (D34, 03-database.md).

Each tick, every server:
1. one Lua call: replace ``presence:inst:{me}`` (``{slug: n, _total: n}``, TTL = window),
   ``ZADD presence:instances <Redis TIME ms> me``, drop members older than the window, and
   return the members inside it (Redis TIME = one clock for every server)
2. one pipeline of ``HGETALL`` over those members -> sum
3. the same ``presence`` text to all of its own campus connections

No Pub/Sub and no leader: a dead server stops refreshing and drops out of the sum within
the window, and its hash expires on its own.

When Redis fails, the last summed message is resent (it doubles as the heartbeat that keeps
clients from reconnecting after 5 s of silence). If Redis was down from the start and there
is no last message yet, this server's own counts are sent instead.
"""

import logging
import time
from collections import Counter
from collections.abc import Iterable, Mapping

from redis.asyncio import Redis

from app.campus.buildings import is_valid_slug
from app.settings import RealtimeConfig
from app.ws.manager import ConnectionManager
from app.ws.protocol import encode_message
from campus_common.redis import PRESENCE_INSTANCES_KEY, presence_inst_key

logger = logging.getLogger(__name__)

ROUTE = "campus"
TOTAL_FIELD = "_total"  # slugs are [a-z0-9-], so this never collides with a building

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


class CampusPresence:
    def __init__(
        self,
        *,
        instance_id: str,
        config: RealtimeConfig,
        manager: ConnectionManager,
    ) -> None:
        self.instance_id = instance_id
        self._config = config
        self._manager = manager
        self._redis: Redis | None = None
        self._script = None
        self._failing = False
        self._last_summary: float | None = None
        self.snapshot: str | None = None  # last presence message text
        self.instances = 0  # servers inside the window at the last tick

    def bind(self, redis: Redis) -> None:
        self._redis = redis
        self._script = redis.register_script(_PUBLISH_SCRIPT)

    def local_fields(self) -> dict[str, int]:
        """This server's hash: connections per building plus ``_total`` (outside included)."""
        counts: Counter[str] = Counter()
        total = 0
        for conn in self._manager.connections(ROUTE):
            total += 1
            building = conn.state.get("building")
            if building is not None:
                counts[building] += 1
        return {TOTAL_FIELD: total, **counts}

    async def publish_and_sum(self) -> tuple[dict[str, int], int, int]:
        """Write this server's counts, then sum every live server's. -> (counts, total, servers)"""
        assert self._redis is not None and self._script is not None
        fields = self.local_fields()
        args: list[str | int] = [
            self.instance_id,
            self._config.presence_window_ms,
            self._config.presence_window_ms,
        ]
        for field, value in fields.items():
            args.extend((field, value))
        members = await self._script(
            keys=[PRESENCE_INSTANCES_KEY, presence_inst_key(self.instance_id)], args=args
        )
        async with self._redis.pipeline(transaction=False) as pipe:
            for member in members:
                pipe.hgetall(presence_inst_key(member))
            hashes = await pipe.execute()
        counts, total = _sum_fields(hashes)
        return counts, total, len(members)

    def local_message(self) -> str:
        """A ``presence`` message from this server's connections only (Redis unavailable)."""
        counts, total = _sum_fields([self.local_fields()])
        return encode_message("presence", counts=counts, total=total)

    async def tick(self) -> None:
        try:
            counts, total, servers = await self.publish_and_sum()
        except Exception as exc:  # Redis down or slow: keep sending the last counts
            if not self._failing:
                logger.warning(
                    "presence update failed (%s); %s",
                    type(exc).__name__,
                    "resending last counts" if self.snapshot else "sending this server's counts",
                )
            self._failing = True
            if self.snapshot is None:
                # Down since start-up: still a heartbeat, or every client reconnects each 5 s
                self._manager.broadcast(ROUTE, self.local_message())
                return
        else:
            if self._failing:
                logger.info("presence update recovered")
            self._failing = False
            self.snapshot = encode_message("presence", counts=counts, total=total)
            self.instances = servers
            self._maybe_log_summary(total)
        if self.snapshot is not None:
            # also a heartbeat: clients reconnect after 5s without any message
            self._manager.broadcast(ROUTE, self.snapshot)

    def _maybe_log_summary(self, total: int) -> None:
        now = time.monotonic()
        if (
            self._last_summary is not None
            and now - self._last_summary < self._config.summary_every_sec
        ):
            return
        self._last_summary = now
        logger.info(
            "presence: instance=%s local=%d total=%d servers=%d",
            self.instance_id,
            self._manager.count(ROUTE),
            total,
            self.instances,
        )

    async def remove_self(self) -> None:
        """Leave the sum right away (shutdown) instead of waiting for the window to pass."""
        if self._redis is None:
            return
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.zrem(PRESENCE_INSTANCES_KEY, self.instance_id)
            pipe.delete(presence_inst_key(self.instance_id))
            await pipe.execute()


def _sum_fields(hashes: Iterable[Mapping[str, str | int]]) -> tuple[dict[str, int], int]:
    """Sum per-server hashes -> (building counts sorted by slug, total)."""
    counts: Counter[str] = Counter()
    total = 0
    for values in hashes:
        for field, raw in values.items():
            try:
                value = int(raw)
            except ValueError:
                continue
            if field == TOTAL_FIELD:
                total += value
            elif value > 0 and is_valid_slug(field):
                counts[field] += value
    return dict(sorted(counts.items())), total

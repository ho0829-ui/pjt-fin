"""Redis Streams helpers shared by the Worker consumers (`events:content`, `events:attempt`).

One rule for every stream (04-api.md §4): consumer group, ACK after processing, a failed
message stays pending and is retried by a later pass (XAUTOCLAIM after `reclaim_idle_ms`),
and after `MAX_RETRIES` retries it goes to `dlq:<stream>` (ACK + XADD in one MULTI).
"""

import logging
from collections.abc import Mapping
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import ResponseError

from campus_common.redis import dlq_stream
from campus_common.time import utc_now

logger = logging.getLogger("app.streams")

MAX_RETRIES = 3
DEFAULT_RECLAIM_IDLE_MS = 60_000
DLQ_MAXLEN = 10_000
_DLQ_RESERVED = frozenset({"source_id", "reason", "failed_at"})

Message = tuple[str, dict[str, str] | None]  # fields None = trimmed/deleted while pending


async def ensure_group(redis: Redis, stream: str, group: str) -> None:
    try:
        await redis.xgroup_create(stream, group, id="0", mkstream=True)
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


def entries(response: Any) -> list[Message]:
    """Normalize XREADGROUP replies (RESP2 list or RESP3 dict) to (id, fields)."""
    if not response:
        return []
    out: list[Message] = []
    if isinstance(response, dict):  # RESP3: {stream: [[(id, fields), ...]]}
        for wrapped in response.values():
            for items in wrapped:
                out.extend((entry[0], entry[1]) for entry in items)
    else:  # RESP2: [[stream, [(id, fields), ...]]]
        for _stream, items in response:
            out.extend((entry[0], entry[1]) for entry in items)
    return out


async def deliveries(redis: Redis, stream: str, group: str, message_id: str) -> int:
    pending = await redis.xpending_range(stream, group, min=message_id, max=message_id, count=1)
    return int(pending[0]["times_delivered"]) if pending else 1


async def to_dlq(
    redis: Redis,
    stream: str,
    group: str,
    message_id: str,
    fields: Mapping[str, str],
    reason: str,
    extra: Mapping[str, str] | None = None,
) -> None:
    """Copy the message to `dlq:<stream>` with `source_id`·`reason`·`failed_at` and ACK it."""
    entry = {
        **{k: v for k, v in fields.items() if k not in _DLQ_RESERVED},
        "source_id": message_id,
        "reason": reason,
        "failed_at": utc_now().isoformat(),
        **(extra or {}),
    }
    async with redis.pipeline(transaction=True) as pipe:
        pipe.xadd(dlq_stream(stream), entry, maxlen=DLQ_MAXLEN, approximate=True)
        pipe.xack(stream, group, message_id)
        await pipe.execute()
    logger.warning("%s message=%s → %s (%s)", stream, message_id, dlq_stream(stream), reason)


async def claim_and_read(
    redis: Redis,
    stream: str,
    group: str,
    consumer: str,
    *,
    count: int,
    block_ms: int | None,
    reclaim_idle_ms: int,
) -> list[Message]:
    """Reclaim idle pending messages (retries) first, then read new ones (up to `count`)."""
    await ensure_group(redis, stream, group)
    claimed = await redis.xautoclaim(
        stream, group, consumer, min_idle_time=reclaim_idle_ms, start_id="0-0", count=count
    )
    messages: list[Message] = [(entry[0], entry[1]) for entry in (claimed[1] if claimed else [])]
    if len(messages) < count:
        response = await redis.xreadgroup(
            group, consumer, {stream: ">"}, count=count - len(messages), block=block_ms
        )
        messages.extend(entries(response))
    return messages

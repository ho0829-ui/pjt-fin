"""Redis access for the `content_admin` domain (A3, D44(15), D45 M9).

- ``events:content``: the content pipeline stream, consumer group ``content-sync`` (Worker).
- ``content:sync:last``: Hash the Worker overwrites after each message that produced a
  sync report (03-database.md: 9 string fields, ``""`` = null, ``force`` ``"1"``/``"0"``).
- ``dlq:events:content``: failed messages (original fields + ``source_id``, ``reason``,
  ``failed_at``).
"""

from collections.abc import Mapping, Sequence
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import ResponseError

from campus_common.redis import STREAM_EVENTS_CONTENT, dlq_stream

CONTENT_GROUP = "content-sync"
LAST_RESULT_KEY = "content:sync:last"
RECENT_FAILURES = 10


def is_missing_stream(error: BaseException) -> bool:
    """``XINFO GROUPS`` on a stream that does not exist yet (→ nothing pending)."""
    return isinstance(error, ResponseError) and "no such key" in str(error).lower()


def group_backlog(groups: Sequence[Mapping[str, Any]], group: str) -> int:
    """lag + pending of ``group`` from an ``XINFO GROUPS`` reply. A missing group or a null
    ``lag`` (Redis cannot tell after a trim/XDEL) counts as 0 (D45 M9)."""
    for info in groups:
        if info.get("name") == group:
            lag = info.get("lag")
            pending = info.get("pending")
            return max(0, int(lag or 0)) + max(0, int(pending or 0))
    return 0


async def read_status(
    redis: Redis,
) -> tuple[int, dict[str, str], list[tuple[str, dict[str, str]]]]:
    """-> (pending, last result hash, latest DLQ entries newest first)."""
    async with redis.pipeline(transaction=False) as pipe:
        pipe.xinfo_groups(STREAM_EVENTS_CONTENT)
        pipe.hgetall(LAST_RESULT_KEY)
        pipe.xrevrange(dlq_stream(STREAM_EVENTS_CONTENT), count=RECENT_FAILURES)
        groups, last, failures = await pipe.execute(raise_on_error=False)
    if isinstance(groups, BaseException):
        if not is_missing_stream(groups):
            raise groups
        groups = []
    for value in (last, failures):
        if isinstance(value, BaseException):
            raise value
    entries = [(str(entry_id), dict(fields or {})) for entry_id, fields in failures]
    return group_backlog(groups, CONTENT_GROUP), dict(last or {}), entries


async def enqueue_sync(redis: Redis, *, only: str | None, force: bool) -> str:
    """``XADD events:content`` in the Worker's message format (04-api.md §4)."""
    fields = {"type": "sync", "force": "1" if force else "0", "requested_by": "admin"}
    if only is not None:
        fields["only"] = only
    return str(await redis.xadd(STREAM_EVENTS_CONTENT, fields))

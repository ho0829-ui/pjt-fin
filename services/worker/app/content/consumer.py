"""`events:content` consumer: one read-and-process pass (`consume_once`).

The long-running loop is `app.runner` (`python -m app`); it also reconciles RAG chunks
after a committed sync (F-TA-2). Prometheus metrics come with F-CTRL. Message fields
(all strings, CI or admin → Worker):

    type          "sync" (required)
    only          building slug, optional — same meaning as `--only`
    force         "0" | "1", optional — same as `--force`
    ref           git commit sha, optional (logged only)
    requested_by  "ci" | "admin" | …, optional (logged only; 1–64 of [0-9A-Za-z._:@-],
                  anything else — e.g. a newline — makes the message invalid)

Sync is idempotent (content_hash), so redelivery is harmless. Validation errors and
conflicts are permanent → ACK + `dlq:events:content`. Other exceptions stay pending and
are retried by a later pass (XAUTOCLAIM); the failure of the last allowed delivery
(1 + MAX_RETRIES) goes to the DLQ right away with the exception type as the reason.

Every message that produced a sync report (`ok`, `invalid`, `conflict`) overwrites the Hash
`content:sync:last` for the admin page (A3, 03-database.md, D45 M9): 9 string fields —
integers in decimal, `force` "1"/"0", a missing `only`/`requested_by` as "". Failures
without a report (bad message, retries used up) only go to the DLQ. Writing the Hash
never changes the message outcome (a Redis error there is logged).
"""

import json
import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import ResponseError

from app.content.paths import ContentRootError
from app.content.spec import SLUG_PATTERN
from app.content.sync import (
    STATUS_CONFLICT,
    STATUS_INVALID,
    STATUS_OK,
    SyncReport,
    SyncUsageError,
    run_sync,
)
from campus_common.redis import STREAM_EVENTS_CONTENT, dlq_stream
from campus_common.time import utc_now

logger = logging.getLogger("app.content.consumer")

CONTENT_GROUP = "content-sync"
LAST_RESULT_KEY = "content:sync:last"
_LAST_STATUSES = frozenset({STATUS_OK, STATUS_INVALID, STATUS_CONFLICT})
MAX_RETRIES = 3
DEFAULT_RECLAIM_IDLE_MS = 60_000
DLQ_MAXLEN = 10_000
_DLQ_ISSUE_LIMIT = 20

_SLUG_RE = re.compile(SLUG_PATTERN)
_REF_RE = re.compile(r"^[0-9A-Za-z._/-]{1,100}$")
_REQUESTED_BY_RE = re.compile(r"^[0-9A-Za-z._:@-]{1,64}$")
_BOOL = {"0": False, "1": True, "false": False, "true": True, "": False}


class InvalidContentEvent(ValueError):
    pass


@dataclass(frozen=True)
class ContentEvent:
    type: str
    only: str | None = None
    force: bool = False
    ref: str | None = None
    requested_by: str | None = None


@dataclass(frozen=True)
class ConsumeOutcome:
    message_id: str
    status: str  # done | dlq | retry
    reason: str | None = None
    report: SyncReport | None = None


SyncHandler = Callable[[ContentEvent], Awaitable[SyncReport]]


def parse_content_event(fields: Mapping[str, str]) -> ContentEvent:
    event_type = fields.get("type")
    if event_type != "sync":
        raise InvalidContentEvent("type은 sync여야 합니다")
    only = fields.get("only") or None
    if only is not None and (len(only) > 64 or not _SLUG_RE.fullmatch(only)):
        raise InvalidContentEvent("only는 건물 slug여야 합니다")
    force_raw = fields.get("force", "").strip().lower()
    if force_raw not in _BOOL:
        raise InvalidContentEvent("force는 0 또는 1이어야 합니다")
    ref = fields.get("ref") or None
    if ref is not None and not _REF_RE.fullmatch(ref):
        raise InvalidContentEvent("ref 형식이 맞지 않습니다")
    requested_by = fields.get("requested_by") or None
    if requested_by is not None and not _REQUESTED_BY_RE.fullmatch(requested_by):
        # Logged as-is, so no control characters / newlines (forged log lines).
        raise InvalidContentEvent("requested_by 형식이 맞지 않습니다")
    return ContentEvent(
        type=event_type, only=only, force=_BOOL[force_raw], ref=ref, requested_by=requested_by
    )


async def handle_content_event(event: ContentEvent) -> SyncReport:
    """Default handler: run the sync for this event. Embedding is not part of the message
    outcome — `app.runner` reconciles `rag_chunks` after a committed sync (F-TA-2)."""
    logger.info(
        "events:content sync only=%s force=%s ref=%s requested_by=%s",
        event.only or "-",
        event.force,
        event.ref or "-",
        event.requested_by or "-",
    )
    return await run_sync(only=event.only, force=event.force)


async def ensure_group(redis: Redis, stream: str, group: str) -> None:
    try:
        await redis.xgroup_create(stream, group, id="0", mkstream=True)
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


def _entries(response: Any) -> list[tuple[str, dict[str, str] | None]]:
    """Normalize XREADGROUP replies (RESP2 list or RESP3 dict) to (id, fields)."""
    if not response:
        return []
    out: list[tuple[str, dict[str, str] | None]] = []
    if isinstance(response, dict):  # RESP3: {stream: [[(id, fields), ...]]}
        for wrapped in response.values():
            for entries in wrapped:
                out.extend((entry[0], entry[1]) for entry in entries)
    else:  # RESP2: [[stream, [(id, fields), ...]]]
        for _stream, entries in response:
            out.extend((entry[0], entry[1]) for entry in entries)
    return out


async def _deliveries(redis: Redis, stream: str, group: str, message_id: str) -> int:
    pending = await redis.xpending_range(stream, group, min=message_id, max=message_id, count=1)
    return int(pending[0]["times_delivered"]) if pending else 1


async def _to_dlq(
    redis: Redis,
    stream: str,
    group: str,
    message_id: str,
    fields: Mapping[str, str],
    reason: str,
    report: SyncReport | None = None,
) -> None:
    entry = {
        **{k: v for k, v in fields.items() if k not in {"source_id", "reason", "failed_at"}},
        "source_id": message_id,
        "reason": reason,
        "failed_at": utc_now().isoformat(),
    }
    if report is not None:
        entry["issues"] = json.dumps(
            [i.to_dict() for i in report.errors[:_DLQ_ISSUE_LIMIT]], ensure_ascii=False
        )
    async with redis.pipeline(transaction=True) as pipe:
        pipe.xadd(dlq_stream(stream), entry, maxlen=DLQ_MAXLEN, approximate=True)
        pipe.xack(stream, group, message_id)
        await pipe.execute()
    logger.warning("events:content message=%s → %s (%s)", message_id, dlq_stream(stream), reason)


def last_result_fields(message_id: str, event: ContentEvent, report: SyncReport) -> dict[str, str]:
    """The `content:sync:last` Hash for one processed message (all values strings)."""
    return {
        "message_id": message_id,
        "status": report.status,
        "finished_at": utc_now().isoformat(),
        "only": event.only or "",
        "force": "1" if event.force else "0",
        "requested_by": event.requested_by or "",
        "total_changes": str(report.total_changes),
        "warnings": str(len(report.warnings)),
        "errors": str(len(report.errors)),
    }


async def _record_last_result(
    redis: Redis, key: str, message_id: str, event: ContentEvent, report: SyncReport
) -> None:
    if report.status not in _LAST_STATUSES:
        return
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.delete(key)
            pipe.hset(key, mapping=last_result_fields(message_id, event, report))
            await pipe.execute()
    except Exception as exc:  # never turns a finished message into a retry
        logger.warning(
            "events:content message=%s: %s not written (%s)",
            message_id,
            key,
            type(exc).__name__,
        )


async def _process(
    redis: Redis,
    stream: str,
    group: str,
    message_id: str,
    fields: dict[str, str] | None,
    handler: SyncHandler,
    max_retries: int,
    last_result_key: str = LAST_RESULT_KEY,
) -> ConsumeOutcome:
    if fields is None:  # trimmed/deleted while pending
        await redis.xack(stream, group, message_id)
        return ConsumeOutcome(message_id, "done", "deleted")
    deliveries = await _deliveries(redis, stream, group, message_id)
    if deliveries > max_retries + 1:
        # Safety net: earlier deliveries never finished (worker killed mid-processing),
        # so the failure below could not route the message to the DLQ.
        reason = f"max_retries({max_retries}): {deliveries - 1}회 전달 후 실패"
        await _to_dlq(redis, stream, group, message_id, fields, reason)
        return ConsumeOutcome(message_id, "dlq", reason)
    try:
        event = parse_content_event(fields)
    except InvalidContentEvent as exc:
        reason = f"invalid_event: {exc}"
        await _to_dlq(redis, stream, group, message_id, fields, reason)
        return ConsumeOutcome(message_id, "dlq", reason)
    try:
        report = await handler(event)
    except (ContentRootError, SyncUsageError) as exc:
        reason = f"{type(exc).__name__}: {exc}"
        await _to_dlq(redis, stream, group, message_id, fields, reason)
        return ConsumeOutcome(message_id, "dlq", reason)
    except Exception as exc:  # transient (DB/IO): leave pending for a later retry
        if deliveries >= max_retries + 1:
            # Last allowed delivery: DLQ now. Type name only — driver messages can carry
            # SQL parameters (content, answers).
            reason = f"max_retries({max_retries}): {type(exc).__name__}"
            await _to_dlq(redis, stream, group, message_id, fields, reason)
            return ConsumeOutcome(message_id, "dlq", reason)
        logger.warning(
            "events:content message=%s failed (%s), delivery %d — will retry",
            message_id,
            type(exc).__name__,
            deliveries,
        )
        return ConsumeOutcome(message_id, "retry", type(exc).__name__)
    if report.ok:
        await redis.xack(stream, group, message_id)
        await _record_last_result(redis, last_result_key, message_id, event, report)
        return ConsumeOutcome(message_id, "done", None, report)
    reason = f"{report.status}: errors={len(report.errors)}"
    await _to_dlq(redis, stream, group, message_id, fields, reason, report)
    await _record_last_result(redis, last_result_key, message_id, event, report)
    return ConsumeOutcome(message_id, "dlq", reason, report)


async def consume_once(
    redis: Redis,
    consumer: str,
    *,
    handler: SyncHandler = handle_content_event,
    stream: str = STREAM_EVENTS_CONTENT,
    group: str = CONTENT_GROUP,
    count: int = 10,
    block_ms: int | None = None,
    reclaim_idle_ms: int = DEFAULT_RECLAIM_IDLE_MS,
    max_retries: int = MAX_RETRIES,
    last_result_key: str = LAST_RESULT_KEY,
) -> list[ConsumeOutcome]:
    """Reclaim idle pending messages (retries), read new ones, process each once."""
    await ensure_group(redis, stream, group)
    claimed = await redis.xautoclaim(
        stream, group, consumer, min_idle_time=reclaim_idle_ms, start_id="0-0", count=count
    )
    messages: list[tuple[str, dict[str, str] | None]] = [
        (entry[0], entry[1]) for entry in (claimed[1] if claimed else [])
    ]
    if len(messages) < count:
        response = await redis.xreadgroup(
            group, consumer, {stream: ">"}, count=count - len(messages), block=block_ms
        )
        messages.extend(_entries(response))
    outcomes: list[ConsumeOutcome] = []
    for message_id, fields in messages:
        outcomes.append(
            await _process(
                redis, stream, group, message_id, fields, handler, max_retries, last_result_key
            )
        )
    return outcomes

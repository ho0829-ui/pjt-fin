"""Business logic for the `content_admin` domain (A3: content sync status + manual run).

Redis values are strings; they are normalised here (D45 M9): ``""`` → null, ``force``
``"1"`` → true and anything else → false (never ``bool("0")``), integers from decimal
strings. A ``content:sync:last`` that cannot be read as a full result is reported as null
(with a warning) instead of failing the page.
"""

import logging
from collections.abc import Mapping
from datetime import UTC, datetime

from redis.asyncio import Redis

from app.repositories import content_admin as repo
from app.schemas.content_admin import (
    ContentSyncAccepted,
    ContentSyncFailure,
    ContentSyncLastResult,
    ContentSyncStatus,
)
from campus_common.time import utc_now

logger = logging.getLogger(__name__)

LAST_STATUSES = frozenset({"ok", "invalid", "conflict"})


def _nullable(value: str | None) -> str | None:
    return value or None


def _flag(value: str | None) -> bool:
    return value == "1"


def _count(value: str | None) -> int:
    if value is None or not value.isdecimal():
        raise ValueError("not a decimal count")
    return int(value)


def _timestamp(value: str | None) -> datetime:
    if not value:
        raise ValueError("empty timestamp")
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _entry_time(entry_id: str) -> datetime:
    """Stream entry IDs start with the Redis time in ms."""
    millis = int(entry_id.split("-", 1)[0])
    return datetime.fromtimestamp(millis / 1000, tz=UTC)


def parse_last_result(raw: Mapping[str, str]) -> ContentSyncLastResult | None:
    if not raw:
        return None
    try:
        status = raw.get("status", "")
        if status not in LAST_STATUSES or not raw.get("message_id"):
            raise ValueError("unknown status or message id")
        return ContentSyncLastResult(
            message_id=raw["message_id"],
            status=status,  # type: ignore[arg-type]  # checked against LAST_STATUSES
            finished_at=_timestamp(raw.get("finished_at")),
            only=_nullable(raw.get("only")),
            force=_flag(raw.get("force")),
            requested_by=_nullable(raw.get("requested_by")),
            total_changes=_count(raw.get("total_changes")),
            warnings=_count(raw.get("warnings")),
            errors=_count(raw.get("errors")),
        )
    except ValueError as exc:
        logger.warning("content:sync:last is malformed (%s); reported as null", exc)
        return None


def parse_failure(entry_id: str, fields: Mapping[str, str]) -> ContentSyncFailure:
    try:
        failed_at = _timestamp(fields.get("failed_at"))
    except ValueError:
        failed_at = _entry_time(entry_id)
    return ContentSyncFailure(
        message_id=fields.get("source_id") or entry_id,
        reason=fields.get("reason") or "",
        failed_at=failed_at,
        only=_nullable(fields.get("only")),
        requested_by=_nullable(fields.get("requested_by")),
    )


async def get_status(redis: Redis) -> ContentSyncStatus:
    pending, last, failures = await repo.read_status(redis)
    return ContentSyncStatus(
        pending=pending,
        last_result=parse_last_result(last),
        recent_failures=[parse_failure(entry_id, fields) for entry_id, fields in failures],
    )


async def request_sync(redis: Redis, *, only: str | None, force: bool) -> ContentSyncAccepted:
    requested_at = utc_now()
    message_id = await repo.enqueue_sync(redis, only=only, force=force)
    logger.info("content sync requested message=%s only=%s force=%s", message_id, only, force)
    return ContentSyncAccepted(
        message_id=message_id, requested_at=requested_at, only=only, force=force
    )

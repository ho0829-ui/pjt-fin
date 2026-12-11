from __future__ import annotations

import contextlib
import logging
from typing import Any

import redis
from celery import shared_task
from django.db import InterfaceError, OperationalError

from apps.common.tasks import record_dlq

logger = logging.getLogger(__name__)

_TRANSIENT_ERRORS = (
    OperationalError,
    InterfaceError,
    redis.exceptions.ConnectionError,
    redis.exceptions.TimeoutError,
    redis.exceptions.BusyLoadingError,
    OSError,
)


@shared_task(
    bind=True,
    name="goldenbell.finalize_event",
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
    ignore_result=True,
)
def finalize_event_task(self: Any, *, event_id: int) -> dict[str, Any]:
    """Thin Celery wrapper around services.finalize_event with transient retry + DLQ (D51, D56)."""
    from apps.goldenbell.services import finalize_event, record_finalize_failure

    try:
        result = finalize_event(event_id)
        return {
            "found": result.found,
            "recomputed": result.recomputed,
            "participants": result.participants,
            "answers_saved": result.answers_saved,
            "question_count": result.question_count,
        }
    except _TRANSIENT_ERRORS as exc:
        retries = int(getattr(self.request, "retries", 0))
        if retries < self.max_retries:
            countdown = 2 ** (retries + 1)
            logger.warning(
                "Transient error finalizing golden bell event=%s retry=%s/%s error=%s",
                event_id,
                retries + 1,
                self.max_retries,
                type(exc).__name__,
            )
            raise self.retry(exc=exc, countdown=countdown) from exc
        logger.error(
            "Golden bell finalize exhausted retries event=%s error=%s",
            event_id,
            type(exc).__name__,
        )
        record_dlq("goldenbell.finalize_event", {"event_id": event_id}, exc)
        with contextlib.suppress(Exception):
            record_finalize_failure(event_id)
        raise
    except Exception as exc:
        logger.error(
            "Permanent error finalizing golden bell event=%s error=%s",
            event_id,
            type(exc).__name__,
        )
        record_dlq("goldenbell.finalize_event", {"event_id": event_id}, exc)
        with contextlib.suppress(Exception):
            record_finalize_failure(event_id)
        raise


@shared_task(
    bind=True,
    name="goldenbell.refinalize_stale",
    max_retries=1,
    acks_late=True,
    reject_on_worker_lost=True,
    ignore_result=True,
)
def refinalize_stale_task(self: Any) -> int:
    """Periodic Beat safety net: re-enqueue finalize_event for ended, unfinalized events (D51)."""
    from apps.goldenbell.services import refinalize_stale_events

    return refinalize_stale_events()

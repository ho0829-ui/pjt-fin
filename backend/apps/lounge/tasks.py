from __future__ import annotations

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
    name="lounge.flush_view_counts",
    max_retries=0,
    acks_late=True,
    reject_on_worker_lost=True,
    ignore_result=True,
)
def flush_view_counts_task(self: Any) -> int:
    """Beat (30s): move Redis ``views:post:{id}`` counters into ``posts.view_count`` (D63).

    No retry: a failed batch is put back into Redis by the service and the next Beat tick
    picks it up. Only unexpected (non-transient) failures go to the DLQ.
    """
    from apps.lounge.services import flush_view_counts

    try:
        return flush_view_counts()
    except _TRANSIENT_ERRORS as exc:
        logger.warning("lounge.flush_view_counts deferred (%s)", type(exc).__name__)
        return 0
    except Exception as exc:
        record_dlq("lounge.flush_view_counts", {}, exc)
        raise

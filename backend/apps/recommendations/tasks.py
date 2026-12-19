from __future__ import annotations

import logging
from typing import Any

import redis
from celery import shared_task
from django.db import InterfaceError, OperationalError

from apps.common.exceptions import ServiceUnavailable
from apps.common.tasks import record_dlq
from apps.recommendations.services import (
    RECOMPUTE_SIMILARITIES_TASK_NAME,
    recompute_similarities,
)

logger = logging.getLogger(__name__)

_TRANSIENT_ERRORS = (
    ServiceUnavailable,
    OperationalError,
    InterfaceError,
    redis.exceptions.ConnectionError,
    redis.exceptions.TimeoutError,
    redis.exceptions.BusyLoadingError,
    OSError,
)


@shared_task(
    bind=True,
    name=RECOMPUTE_SIMILARITIES_TASK_NAME,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
    ignore_result=True,
)
def recompute_similarities_task(self: Any) -> dict[str, int]:
    """Thin Celery wrapper around services.recompute_similarities with transient retry + DLQ."""
    try:
        return recompute_similarities()
    except _TRANSIENT_ERRORS as exc:
        retries = int(getattr(self.request, "retries", 0))
        if retries < self.max_retries:
            countdown = 2 ** (retries + 1)
            logger.warning(
                "Transient error in %s retry=%s/%s error=%s",
                RECOMPUTE_SIMILARITIES_TASK_NAME,
                retries + 1,
                self.max_retries,
                type(exc).__name__,
            )
            raise self.retry(exc=exc, countdown=countdown) from exc
        logger.error(
            "%s exhausted retries error=%s",
            RECOMPUTE_SIMILARITIES_TASK_NAME,
            type(exc).__name__,
        )
        record_dlq(RECOMPUTE_SIMILARITIES_TASK_NAME, {}, exc)
        raise
    except Exception as exc:
        logger.error(
            "Permanent error in %s error=%s",
            RECOMPUTE_SIMILARITIES_TASK_NAME,
            type(exc).__name__,
        )
        record_dlq(RECOMPUTE_SIMILARITIES_TASK_NAME, {}, exc)
        raise

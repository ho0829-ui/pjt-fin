from __future__ import annotations

import contextlib
import logging
from typing import Any

import redis
from celery import shared_task
from django.db import InterfaceError, OperationalError

from apps.advisor.services import (
    ADVISOR_DAILY_MAINTENANCE_TASK_NAME,
    ADVISOR_RUN_TASK_NAME,
)
from apps.common.exceptions import ServiceUnavailable
from apps.common.tasks import record_dlq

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
    name=ADVISOR_RUN_TASK_NAME,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
    ignore_result=True,
)
def run_for_attempt_task(self: Any, attempt_id: int) -> dict[str, Any]:
    """Thin Celery wrapper around services.run_for_attempt with transient retry + DLQ (D56, D62)."""
    from apps.advisor.services import record_attempt_task_failure, run_for_attempt

    failure_info: dict[str, int] = {}
    try:
        result = run_for_attempt(attempt_id, failure_info=failure_info)
        return {
            "status": result.status,
            "reason": result.reason,
            "agent_run_id": result.agent_run_id,
            "assignment_id": result.assignment_id,
            "reviews_updated": result.reviews_updated,
            "tokens": result.tokens,
        }
    except _TRANSIENT_ERRORS as exc:
        retries = int(getattr(self.request, "retries", 0))
        if retries < self.max_retries:
            countdown = 2 ** (retries + 1)
            logger.warning(
                "Transient error in advisor.run_for_attempt attempt_id=%s retry=%s/%s error=%s",
                attempt_id,
                retries + 1,
                self.max_retries,
                type(exc).__name__,
            )
            raise self.retry(exc=exc, countdown=countdown) from exc
        logger.error(
            "advisor.run_for_attempt exhausted retries attempt_id=%s error=%s",
            attempt_id,
            type(exc).__name__,
        )
        record_dlq(ADVISOR_RUN_TASK_NAME, {"attempt_id": attempt_id}, exc)
        with contextlib.suppress(Exception):
            record_attempt_task_failure(
                attempt_id,
                f"transient:{type(exc).__name__}",
                step_count=failure_info.get("step_count", 0),
                tokens=failure_info.get("tokens", 0),
            )
        raise
    except Exception as exc:
        logger.error(
            "Permanent error in advisor.run_for_attempt attempt_id=%s error=%s",
            attempt_id,
            type(exc).__name__,
        )
        record_dlq(ADVISOR_RUN_TASK_NAME, {"attempt_id": attempt_id}, exc)
        with contextlib.suppress(Exception):
            record_attempt_task_failure(
                attempt_id,
                f"error:{type(exc).__name__}",
                step_count=failure_info.get("step_count", 0),
                tokens=failure_info.get("tokens", 0),
            )
        raise


@shared_task(
    bind=True,
    name=ADVISOR_DAILY_MAINTENANCE_TASK_NAME,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
    ignore_result=True,
)
def daily_maintenance_task(self: Any) -> dict[str, Any]:
    """Thin Celery Beat wrapper around services.run_daily_maintenance (daily KST midnight, D56)."""
    from apps.advisor.services import run_daily_maintenance

    try:
        result = run_daily_maintenance()
        return {
            "expired_assignments": result.expired_assignments,
            "semcache_deleted": result.semcache_deleted,
            "semcache_skipped": result.semcache_skipped,
        }
    except _TRANSIENT_ERRORS as exc:
        retries = int(getattr(self.request, "retries", 0))
        if retries < self.max_retries:
            countdown = 2 ** (retries + 1)
            logger.warning(
                "Transient error in advisor.daily_maintenance retry=%s/%s error=%s",
                retries + 1,
                self.max_retries,
                type(exc).__name__,
            )
            raise self.retry(exc=exc, countdown=countdown) from exc
        logger.error(
            "advisor.daily_maintenance exhausted retries error=%s",
            type(exc).__name__,
        )
        record_dlq(ADVISOR_DAILY_MAINTENANCE_TASK_NAME, {}, exc)
        raise
    except Exception as exc:
        logger.error(
            "Permanent error in advisor.daily_maintenance error=%s",
            type(exc).__name__,
        )
        record_dlq(ADVISOR_DAILY_MAINTENANCE_TASK_NAME, {}, exc)
        raise

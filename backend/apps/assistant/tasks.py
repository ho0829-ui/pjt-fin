"""Celery tasks for assistant content sync and RAG embedding (D53, D56)."""

from __future__ import annotations

import contextlib
import logging
import uuid
from typing import Any

import redis
from celery import shared_task
from django.db import InterfaceError, OperationalError

from apps.assistant.content_sync import (
    CONTENT_SYNC_TASK_NAME,
    SyncReport,
    SyncUsageError,
    clear_sync_pending,
    record_sync_last_result,
    sync_content,
)
from apps.assistant.embed import reconcile_rag_chunks
from apps.common.exceptions import ServiceUnavailable
from apps.common.tasks import record_dlq

logger = logging.getLogger(__name__)

_TRANSIENT_ERRORS = (
    OperationalError,
    InterfaceError,
    ServiceUnavailable,
    redis.exceptions.ConnectionError,
    redis.exceptions.TimeoutError,
    redis.exceptions.BusyLoadingError,
    OSError,
)


def run_sync_and_embed(
    *,
    message_id: str,
    only: str | None = None,
    force: bool = False,
    ref: str | None = None,
    requested_by: str | None = None,
    content_dir: str | None = None,
    schemas_dir: str | None = None,
) -> dict[str, Any]:
    """Pure service function: sync content DB first, record status, then reconcile RAG chunks."""
    report: SyncReport = sync_content(
        content_dir=content_dir,
        schemas_dir=schemas_dir,
        only=only,
        force=force,
        dry_run=False,
    )
    record_sync_last_result(
        message_id=message_id,
        report=report,
        requested_by=requested_by,
    )
    result: dict[str, Any] = {"sync": report.to_dict(), "embed": None}
    if report.status != "ok":
        error_locations = [f"{issue.file}: {issue.field}" for issue in report.errors[:20]]
        logger.warning(
            "Content sync finished with status=%s errors=%s locations=%s",
            report.status,
            len(report.errors),
            error_locations,
        )
        record_dlq(
            CONTENT_SYNC_TASK_NAME,
            {
                "message_id": message_id,
                "only": only,
                "force": force,
                "ref": ref,
                "requested_by": requested_by,
                "error_locations": error_locations,
            },
            f"{report.status}: errors={len(report.errors)}",
        )
        return result

    embed_report = reconcile_rag_chunks(
        only=only,
        all_rebuild=force,
        dry_run=False,
    )
    result["embed"] = embed_report.to_dict()
    return result


@shared_task(
    bind=True,
    name=CONTENT_SYNC_TASK_NAME,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
    ignore_result=True,
)
def sync_and_embed_content_task(
    self: Any,
    *,
    only: str | None = None,
    force: bool = False,
    ref: str | None = None,
    requested_by: str | None = None,
) -> dict[str, Any]:
    """Thin Celery wrapper for content sync + RAG chunk reconciliation (D53, D56)."""
    task_id = str(getattr(self.request, "id", None) or uuid.uuid4())
    payload = {
        "message_id": task_id,
        "only": only,
        "force": force,
        "ref": ref,
        "requested_by": requested_by,
    }
    retrying = False
    try:
        return run_sync_and_embed(
            message_id=task_id,
            only=only,
            force=force,
            ref=ref,
            requested_by=requested_by,
        )
    except _TRANSIENT_ERRORS as exc:
        retries = int(getattr(self.request, "retries", 0))
        if retries < self.max_retries:
            retrying = True
            countdown = 2 ** (retries + 1)
            logger.warning(
                "Transient error in %s task_id=%s retry=%s/%s error=%s",
                CONTENT_SYNC_TASK_NAME,
                task_id,
                retries + 1,
                self.max_retries,
                type(exc).__name__,
            )
            raise self.retry(exc=exc, countdown=countdown) from exc
        logger.error(
            "%s exhausted retries task_id=%s error=%s",
            CONTENT_SYNC_TASK_NAME,
            task_id,
            type(exc).__name__,
        )
        with contextlib.suppress(Exception):
            record_dlq(CONTENT_SYNC_TASK_NAME, payload, exc)
        raise
    except (SyncUsageError, Exception) as exc:
        logger.error(
            "Permanent error in %s task_id=%s error=%s",
            CONTENT_SYNC_TASK_NAME,
            task_id,
            type(exc).__name__,
        )
        with contextlib.suppress(Exception):
            record_dlq(CONTENT_SYNC_TASK_NAME, payload, exc)
        raise
    finally:
        if not retrying:
            clear_sync_pending(task_id)

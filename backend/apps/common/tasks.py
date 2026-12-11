from __future__ import annotations

import json
import logging
from typing import Any

from celery import shared_task
from django.db import transaction

from apps.common.logging import get_trace_id, redact_emails
from apps.common.redis import get_redis, rkey
from apps.common.time import utc_now

logger = logging.getLogger(__name__)

DLQ_MAX_LEN = 1000


def _redact_payload(value: Any) -> Any:
    if isinstance(value, str):
        return redact_emails(value)
    if isinstance(value, dict):
        return {
            redact_emails(str(k)) if isinstance(k, str) else k: _redact_payload(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact_payload(item) for item in value]
    if isinstance(value, tuple):
        return [_redact_payload(item) for item in value]
    return value


@shared_task(name="apps.common.tasks.ping")
def ping() -> str:
    return "pong"


def publish_on_commit(task: Any, *args: Any, **kwargs: Any) -> None:
    """Enqueue a Celery task only after the enclosing DB transaction commits.

    Propagates the active trace_id via Celery task headers and logs/swallows
    broker publish failures so the committed request succeeds.
    """
    trace_id = get_trace_id()

    def _enqueue() -> None:
        try:
            if hasattr(task, "apply_async"):
                headers = {"trace_id": trace_id} if trace_id else {}
                task.apply_async(args=args, kwargs=kwargs, headers=headers)
            else:
                task.delay(*args, **kwargs)
        except Exception:
            task_name = getattr(task, "name", repr(task))
            logger.exception("Failed to enqueue Celery task %s after commit", task_name)

    transaction.on_commit(_enqueue)


def record_dlq(
    task_name: str,
    payload: Any,
    error: Exception | str,
    *,
    max_len: int = DLQ_MAX_LEN,
) -> int:
    """Record a permanently failed task entry in Redis under rkey('dlq', task_name).

    Masks raw email addresses in both payload and error before writing to Redis.
    """
    if max_len < 1:
        raise ValueError("max_len must be >= 1")
    key = rkey("dlq", task_name)
    entry = json.dumps(
        {
            "task_name": task_name,
            "payload": _redact_payload(payload),
            "error": redact_emails(str(error)),
            "recorded_at": utc_now().isoformat(),
            "trace_id": get_trace_id() or None,
        },
        ensure_ascii=False,
        default=str,
    )
    client = get_redis()
    pipe = client.pipeline()
    pipe.lpush(key, entry)
    pipe.ltrim(key, 0, max_len - 1)
    results = pipe.execute()
    return min(int(results[0]), max_len)

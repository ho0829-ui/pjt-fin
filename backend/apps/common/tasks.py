from __future__ import annotations

import json
import logging
from typing import Any

from celery import shared_task
from django.db import transaction

from apps.common.logging import get_trace_id
from apps.common.redis import get_redis, rkey
from apps.common.time import utc_now

logger = logging.getLogger(__name__)

DLQ_MAX_LEN = 1000


@shared_task(name="apps.common.tasks.ping")
def ping() -> str:
    return "pong"


def publish_on_commit(task: Any, *args: Any, **kwargs: Any) -> None:
    """Enqueue a Celery task only after the enclosing DB transaction commits.

    Broker/publish failures are logged and swallowed so the committed request succeeds.
    """

    def _enqueue() -> None:
        try:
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
    """Record a permanently failed task entry in Redis under rkey('dlq', task_name)."""
    if max_len < 1:
        raise ValueError("max_len must be >= 1")
    key = rkey("dlq", task_name)
    entry = json.dumps(
        {
            "task_name": task_name,
            "payload": payload,
            "error": str(error),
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

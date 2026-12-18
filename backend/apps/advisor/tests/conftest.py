from __future__ import annotations

from collections.abc import Iterator

import pytest

from apps.advisor.services import (
    ADVISOR_DAILY_MAINTENANCE_TASK_NAME,
    ADVISOR_RUN_TASK_NAME,
)
from apps.assistant.guards import ai_budget_key
from apps.common.redis import get_redis, rkey


@pytest.fixture(autouse=True)
def _clean_advisor_redis_keys() -> Iterator[None]:
    """Keep advisor DLQ and budget test keys isolated between tests without touching other keys."""
    keys = [
        rkey("dlq", ADVISOR_RUN_TASK_NAME),
        rkey("dlq", ADVISOR_DAILY_MAINTENANCE_TASK_NAME),
        ai_budget_key(),
    ]
    client = get_redis()
    client.delete(*keys)
    yield
    client.delete(*keys)

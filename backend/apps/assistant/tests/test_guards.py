from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from unittest.mock import patch

import pytest
from django.conf import settings
from django.test import override_settings

from apps.assistant import guards
from apps.common.exceptions import RateLimited
from apps.common.redis import get_redis
from apps.common.time import service_date


def test_enforce_ai_rpm_boundary_and_disabled() -> None:
    user_id = 101
    with override_settings(AI_USER_RPM=2):
        r1 = guards.enforce_ai_rpm(user_id)
        r2 = guards.enforce_ai_rpm(user_id)
        assert r1 is not None and r1.remaining == 1
        assert r2 is not None and r2.remaining == 0

        with pytest.raises(RateLimited) as exc_info:
            guards.enforce_ai_rpm(user_id)
        assert exc_info.value.status_code == 429

    # AI_USER_RPM=0 disables rate limiting completely.
    with override_settings(AI_USER_RPM=0):
        assert guards.enforce_ai_rpm(user_id) is None
        assert guards.enforce_ai_rpm(user_id) is None


def test_take_daily_question_atomic_under_concurrency_and_ttl() -> None:
    user_id = 202
    day = date(2026, 12, 12)
    limit = 5

    def attempt(_: int) -> date | None:
        return guards.take_daily_question(user_id, limit=limit, day=day)

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(attempt, range(24)))

    assert sum(1 for taken in results if taken is not None) == limit
    assert {taken for taken in results if taken is not None} == {day}
    assert guards.used_today(user_id, day=day) == limit

    ttl = get_redis().ttl(guards.ai_usage_key(user_id, day=day))
    assert 0 < ttl <= guards.AI_USAGE_TTL_SEC


def test_refund_daily_question_clamps_at_zero() -> None:
    user_id = 303
    day = date(2026, 12, 12)

    assert guards.refund_daily_question(user_id, day=day) == 0
    assert guards.take_daily_question(user_id, limit=3, day=day) == day
    assert guards.take_daily_question(user_id, limit=3, day=day) == day
    assert guards.used_today(user_id, day=day) == 2

    assert guards.refund_daily_question(user_id, day=day) == 1
    assert guards.refund_daily_question(user_id, day=day) == 0
    assert guards.refund_daily_question(user_id, day=day) == 0
    assert guards.used_today(user_id, day=day) == 0


def test_daily_limit_zero_refuses_all_without_writing_redis() -> None:
    user_id = 404
    day = date(2026, 12, 12)

    with override_settings(AI_USER_DAILY_LIMIT=0):
        assert guards.take_daily_question(user_id, day=day) is None
        assert guards.used_today(user_id, day=day) == 0
        assert get_redis().exists(guards.ai_usage_key(user_id, day=day)) == 0


def test_kst_service_date_boundary_creates_distinct_keys() -> None:
    # 2026-12-12 14:59:59 UTC == 2026-12-12 23:59:59 KST
    # 2026-12-12 15:00:00 UTC == 2026-12-13 00:00:00 KST
    before_midnight_kst = service_date(datetime(2026, 12, 12, 14, 59, 59, tzinfo=UTC))
    after_midnight_kst = service_date(datetime(2026, 12, 12, 15, 0, 0, tzinfo=UTC))

    assert before_midnight_kst == date(2026, 12, 12)
    assert after_midnight_kst == date(2026, 12, 13)
    assert guards.ai_usage_key(1, day=before_midnight_kst).endswith(":ai:usage:1:20261212")
    assert guards.ai_usage_key(1, day=after_midnight_kst).endswith(":ai:usage:1:20261213")


def test_is_budget_exceeded_read_only_and_threshold() -> None:
    day = date(2026, 12, 12)
    key = guards.ai_budget_key(day=day)
    client = get_redis()

    # Empty/None limit -> always False, never writes to Redis.
    with override_settings(
        LLM_MODE="mock",
        LLM_MOCK_SCENARIO="ok",
        AI_DAILY_BUDGET_TOKENS=None,
    ):
        assert guards.is_budget_exceeded(day=day) is False
        assert client.exists(key) == 0

    # With limit=1000: absent or 999 -> False; 1000 -> True.
    with override_settings(
        LLM_MODE="live",
        LLM_MOCK_SCENARIO="ok",
        AI_DAILY_BUDGET_TOKENS=1000,
    ):
        assert guards.is_budget_exceeded(day=day) is False
        assert client.exists(key) == 0

        client.set(key, "999", ex=60)
        assert guards.is_budget_exceeded(day=day) is False

        client.set(key, "1000", ex=60)
        assert guards.is_budget_exceeded(day=day) is True

    # Mock scenario budget_exceeded reports True even when Redis is empty.
    client.delete(key)
    with override_settings(
        LLM_MODE="mock",
        LLM_MOCK_SCENARIO="budget_exceeded",
        AI_DAILY_BUDGET_TOKENS=None,
    ):
        assert guards.is_budget_exceeded(day=day) is True
        assert client.exists(key) == 0


def test_ai_budget_key_matches_shared_rkey_contract() -> None:
    day = date(2026, 12, 12)
    prefix = settings.REDIS_KEY_PREFIX.strip().rstrip(":")
    assert guards.ai_budget_key(day=day) == f"{prefix}:ai:budget:20261212"

    with override_settings(REDIS_KEY_PREFIX=""):
        assert guards.ai_budget_key(day=day) == "ai:budget:20261212"

    with override_settings(REDIS_KEY_PREFIX="slot3:"):
        assert guards.ai_budget_key(day=day) == "slot3:ai:budget:20261212"


def test_take_returns_service_day_and_refund_after_midnight_hits_that_day() -> None:
    user_id = 505
    before = datetime(2026, 12, 12, 14, 59, 59, tzinfo=UTC)  # 23:59:59 KST
    after = datetime(2026, 12, 12, 15, 0, 1, tzinfo=UTC)  # 00:00:01 KST next day

    with patch("apps.common.time.utc_now", return_value=before):
        taken_day = guards.take_daily_question(user_id, limit=3)
    assert taken_day == date(2026, 12, 12)

    with patch("apps.common.time.utc_now", return_value=after):
        assert guards.take_daily_question(user_id, limit=3) == date(2026, 12, 13)
        guards.refund_daily_question(user_id, day=taken_day)
        assert guards.used_today(user_id) == 1  # the new day's slot is untouched

    assert guards.used_today(user_id, day=date(2026, 12, 12)) == 0

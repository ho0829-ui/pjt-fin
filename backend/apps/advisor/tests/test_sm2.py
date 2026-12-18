from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest import mock

import pytest
from django.db import OperationalError

from apps.advisor import services, sm2
from apps.advisor.models import ReviewSchedule
from apps.advisor.tests.helpers import make_attempt, make_user, seed_lab_fixture
from apps.common.redis import get_redis


def test_sm2_interval_increases_on_correct_answers() -> None:
    t0 = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
    s1 = sm2.next_state(None, is_correct=True, hint_level=0, at=t0)
    assert s1.streak == 1
    assert s1.interval_days == 1
    assert s1.ease == 2.6
    assert s1.next_review_at == t0 + timedelta(days=1)

    t1 = t0 + timedelta(days=1)
    s2 = sm2.next_state(s1, is_correct=True, hint_level=1, at=t1)
    assert s2.streak == 2
    assert s2.interval_days == 3
    assert s2.ease == 2.6  # hint 1 -> q=4 -> delta 0.0
    assert s2.next_review_at == t1 + timedelta(days=3)

    t2 = t1 + timedelta(days=3)
    s3 = sm2.next_state(s2, is_correct=True, hint_level=0, at=t2)
    assert s3.streak == 3
    assert s3.ease == 2.7
    assert s3.interval_days == round(3 * 2.7)  # 8
    assert s3.next_review_at == t2 + timedelta(days=8)


def test_sm2_interval_resets_and_ease_drops_on_wrong_answer() -> None:
    t0 = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
    prev = sm2.ReviewState(
        interval_days=10,
        ease=2.5,
        streak=4,
        next_review_at=t0 + timedelta(days=10),
    )
    wrong = sm2.next_state(prev, is_correct=False, hint_level=2, at=t0 + timedelta(days=10))
    assert wrong.streak == 0
    assert wrong.interval_days == 1
    assert wrong.ease == 2.3

    # Floor ease at MIN_EASE
    low = sm2.ReviewState(interval_days=1, ease=1.35, streak=0, next_review_at=t0)
    wrong2 = sm2.next_state(low, is_correct=False, hint_level=3, at=t0 + timedelta(days=1))
    assert wrong2.ease == sm2.MIN_EASE


def test_sm2_interval_capped_and_out_of_order_guard() -> None:
    t0 = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
    huge = sm2.ReviewState(
        interval_days=150,
        ease=2.5,
        streak=6,
        next_review_at=t0 + timedelta(days=150),
    )
    capped = sm2.next_state(huge, is_correct=True, hint_level=0, at=t0 + timedelta(days=150))
    assert capped.interval_days == sm2.MAX_INTERVAL_DAYS
    assert sm2.should_apply(capped, t0 + timedelta(days=149)) is False
    assert sm2.should_apply(capped, t0 + timedelta(days=150)) is True


@pytest.mark.django_db
def test_same_attempt_runs_sm2_only_once_via_redis_set_nx() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture()
    attempt = make_attempt(user=user, question=suite["question"], is_correct=True, hint_level=0)

    first = services.run_for_attempt(attempt.id)
    assert first.reviews_updated == 1
    schedule = ReviewSchedule.objects.get(user=user, concept=suite["concept"])
    assert schedule.streak == 1
    assert schedule.interval_days == 1
    assert get_redis().exists(services.reviewed_key(attempt.id)) == 1

    # Second execution of the exact same attempt_id must not increment streak again.
    second = services.run_for_attempt(attempt.id)
    assert second.reviews_updated == 0
    schedule.refresh_from_db()
    assert schedule.streak == 1
    assert schedule.interval_days == 1


@pytest.mark.django_db
def test_sm2_falls_back_to_experiment_concepts_and_runs_under_zero_limit_and_budget(
    settings: object,
) -> None:
    settings.ADVISOR_USER_DAILY_RUNS = 0
    settings.LLM_MODE = "mock"
    settings.LLM_MOCK_SCENARIO = "budget_exceeded"

    user = make_user(verified=True)
    suite = seed_lab_fixture(link_question_concepts=False)
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, hint_level=0)

    result = services.run_for_attempt(attempt.id)
    assert result.reviews_updated == 1
    assert result.status == "skipped"
    assert result.reason == "budget_exceeded"
    schedule = ReviewSchedule.objects.get(user=user, concept=suite["concept"])
    assert schedule.streak == 0
    assert schedule.interval_days == 1


@pytest.mark.django_db
def test_sm2_releases_redis_claim_on_db_error_for_retry() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture()
    attempt = make_attempt(user=user, question=suite["question"], is_correct=True)

    with mock.patch.object(
        ReviewSchedule.objects,
        "create",
        side_effect=OperationalError("transient db error"),
    ):
        with pytest.raises(OperationalError):
            services.run_for_attempt(attempt.id)

    assert get_redis().exists(services.reviewed_key(attempt.id)) == 0
    retry_result = services.run_for_attempt(attempt.id)
    assert retry_result.reviews_updated == 1
    assert ReviewSchedule.objects.filter(user=user, concept=suite["concept"]).exists()


@pytest.mark.django_db
def test_sm2_claim_key_short_ttl_on_base_exception_and_2day_ttl_on_success() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture()
    attempt = make_attempt(user=user, question=suite["question"], is_correct=True)
    key = services.reviewed_key(attempt.id)

    # Worker death (BaseException, e.g. SystemExit) leaves only a short claim TTL (<= 600s).
    with mock.patch.object(
        ReviewSchedule.objects,
        "create",
        side_effect=SystemExit(1),
    ):
        with pytest.raises(SystemExit):
            services.run_for_attempt(attempt.id)

    claim_ttl = get_redis().ttl(key)
    assert 0 < claim_ttl <= services.REVIEWED_CLAIM_TTL_SEC
    assert ReviewSchedule.objects.filter(user=user, concept=suite["concept"]).count() == 0

    # Once the short claim expires, redelivery applies SM-2 and extends TTL to 2 days.
    get_redis().delete(key)
    recovered = services.run_for_attempt(attempt.id)
    assert recovered.reviews_updated == 1
    assert ReviewSchedule.objects.filter(user=user, concept=suite["concept"]).count() == 1
    done_ttl = get_redis().ttl(key)
    assert services.REVIEWED_TTL_SEC - 60 <= done_ttl <= services.REVIEWED_TTL_SEC

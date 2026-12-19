from __future__ import annotations

import math
import secrets
from datetime import timedelta
from typing import Any

import pytest
from django.db import OperationalError
from django.utils import timezone

from apps.accounts.models import User
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.common.redis import get_redis, rkey
from apps.labs.models import Experiment, ExperimentStatus, ExperimentType, ExperimentTypeKey
from apps.quizzes.models import (
    AttemptContext,
    ExperimentProgress,
    ProgressStatus,
    Question,
    QuestionKind,
    QuizAttempt,
)
from apps.recommendations.engine import compute_similarities
from apps.recommendations.models import ItemSimilarity
from apps.recommendations.services import RECOMPUTE_SIMILARITIES_TASK_NAME
from apps.recommendations.tasks import recompute_similarities_task


def test_compute_similarities_drops_under_2_common_users_and_computes_cosine() -> None:
    # Exp 1: users {1, 2, 3} (|A|=3)
    # Exp 2: users {1, 2, 4} (|B|=3) -> common=2 -> 2 / sqrt(9) = 2/3
    # Exp 3: users {1, 5}    (|C|=2) -> common with 1 is 1 (<2, dropped), common with 2 is 1 (<2)
    pairs = [
        (1, 1),
        (1, 1),  # duplicate pair ignored
        (2, 1),
        (3, 1),
        (1, 2),
        (2, 2),
        (4, 2),
        (1, 3),
        (5, 3),
    ]
    res = compute_similarities(pairs)
    expected = round(2 / math.sqrt(3 * 3), 6)
    assert set(res.keys()) == {1, 2}
    assert res[1] == [(2, expected)]
    assert res[2] == [(1, expected)]


def test_compute_similarities_top_20_cap_and_deterministic_tie_break() -> None:
    # Source exp 100 shares 2 users with 25 other experiments (ids 1..25)
    # Exp 1..5 share 3 users (higher cosine), exp 6..25 share 2 users (tied cosine)
    pairs: list[tuple[int, int]] = [(1, 100), (2, 100), (3, 100)]
    for exp_id in range(1, 6):
        pairs.extend([(1, exp_id), (2, exp_id), (3, exp_id)])
    for exp_id in range(6, 26):
        pairs.extend([(1, exp_id), (2, exp_id)])

    res = compute_similarities(pairs, top_k=20)
    neighbors = res[100]
    assert len(neighbors) == 20
    # Top 5 are 1..5 (score 1.0), next 15 are 6..20 (tie broken by target_id asc)
    assert [target for target, _ in neighbors] == list(range(1, 21))
    assert all(score == 1.0 for _, score in neighbors[:5])
    expected_lower = round(2 / math.sqrt(3 * 2), 6)
    assert all(score == expected_lower for _, score in neighbors[5:])


def test_compute_similarities_empty_input() -> None:
    assert compute_similarities([]) == {}


def _make_user(tag: str) -> User:
    s = secrets.token_hex(4)
    return User.objects.create_user(
        email=f"{tag}-{s}@example.com",
        password=secrets.token_urlsafe(12),
        nickname=f"{tag[:5]}{s[:4]}",
    )


@pytest.mark.django_db
def test_recompute_similarities_task_replaces_idempotently_and_clears_stale() -> None:
    bldg, _ = Building.objects.get_or_create(
        slug="os",
        defaults={
            "kind": BuildingKind.LAB,
            "status": BuildingStatus.OPEN,
            "name": "운영체제 연구동",
            "map_slot": "os",
            "color": "#F28C38",
        },
    )
    etype, _ = ExperimentType.objects.get_or_create(
        key=ExperimentTypeKey.CPU_SCHEDULER,
        defaults={"name": "CPU Scheduler"},
    )
    exp_a = Experiment.objects.create(
        slug="sim-a",
        building=bldg,
        type=etype,
        title="A",
        status=ExperimentStatus.PUBLISHED,
    )
    exp_b = Experiment.objects.create(
        slug="sim-b",
        building=bldg,
        type=etype,
        title="B",
        status=ExperimentStatus.PUBLISHED,
    )
    exp_stale = Experiment.objects.create(
        slug="sim-stale",
        building=bldg,
        type=etype,
        title="Stale",
        status=ExperimentStatus.PUBLISHED,
    )

    q_b = Question.objects.create(
        experiment=exp_b,
        key="q1",
        kind=QuestionKind.OX,
        body="질문",
        answer=True,
    )
    q_stale = Question.objects.create(
        experiment=exp_stale,
        key="q1",
        kind=QuestionKind.OX,
        body="질문",
        answer=True,
    )

    u1 = _make_user("sim1")
    u2 = _make_user("sim2")
    u3 = _make_user("sim3")

    # u1 & u2 completed exp_a AND attempted exp_b (context=experiment) -> common=2
    for u in (u1, u2):
        ExperimentProgress.objects.create(
            user=u,
            experiment=exp_a,
            status=ProgressStatus.COMPLETED,
            last_visited_at=timezone.now(),
        )
        QuizAttempt.objects.create(
            user=u,
            question=q_b,
            context=AttemptContext.EXPERIMENT,
            answer=True,
            is_correct=True,
        )

    # u3 has in_progress on exp_a & review attempt on exp_stale -> must be ignored
    ExperimentProgress.objects.create(
        user=u3,
        experiment=exp_a,
        status=ProgressStatus.IN_PROGRESS,
    )
    QuizAttempt.objects.create(
        user=u3,
        question=q_stale,
        context=AttemptContext.REVIEW,
        answer=True,
        is_correct=True,
    )

    # Pre-existing stale row for exp_stale and outdated score for exp_a -> exp_b
    old_time = timezone.now() - timedelta(hours=2)
    ItemSimilarity.objects.create(
        source_experiment=exp_stale,
        target_experiment=exp_a,
        score=0.5,
        computed_at=old_time,
    )
    ItemSimilarity.objects.create(
        source_experiment=exp_a,
        target_experiment=exp_b,
        score=0.1,
        computed_at=old_time,
    )

    # First run
    summary1 = recompute_similarities_task.apply().get()
    assert summary1["sources_updated"] == 2
    assert summary1["sources_cleared"] == 1
    assert summary1["rows_written"] == 2

    rows = list(ItemSimilarity.objects.order_by("source_experiment_id", "target_experiment_id"))
    assert len(rows) == 2
    assert not ItemSimilarity.objects.filter(source_experiment=exp_stale).exists()
    row_ab = ItemSimilarity.objects.get(source_experiment=exp_a, target_experiment=exp_b)
    assert row_ab.score == pytest.approx(1.0)
    assert row_ab.computed_at > old_time

    # Second run: idempotent, no duplicates
    summary2 = recompute_similarities_task.apply().get()
    assert summary2["rows_written"] == 2
    assert ItemSimilarity.objects.count() == 2


def test_recompute_similarities_task_d56_options_and_dlq(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert recompute_similarities_task.name == RECOMPUTE_SIMILARITIES_TASK_NAME
    assert recompute_similarities_task.acks_late is True
    assert recompute_similarities_task.reject_on_worker_lost is True
    assert recompute_similarities_task.max_retries == 3

    dlq_key = rkey("dlq", RECOMPUTE_SIMILARITIES_TASK_NAME)
    get_redis().delete(dlq_key)
    try:
        # Permanent error -> immediately recorded in DLQ
        def _boom() -> dict[str, int]:
            raise ValueError("unexpected permanent failure")

        monkeypatch.setattr("apps.recommendations.tasks.recompute_similarities", _boom)
        with pytest.raises(ValueError, match="unexpected permanent failure"):
            recompute_similarities_task.apply(throw=True)
        assert get_redis().llen(dlq_key) == 1

        # Transient error retries with backoff
        retry_calls: list[dict[str, Any]] = []

        def _transient() -> dict[str, int]:
            raise OperationalError("db connection lost")

        def _fake_retry(*, exc: Exception, countdown: int) -> Exception:
            retry_calls.append({"exc": exc, "countdown": countdown})
            return exc

        monkeypatch.setattr("apps.recommendations.tasks.recompute_similarities", _transient)
        monkeypatch.setattr(recompute_similarities_task, "retry", _fake_retry)
        with pytest.raises(OperationalError, match="db connection lost"):
            recompute_similarities_task.apply(throw=True)
        assert len(retry_calls) == 1
        assert retry_calls[0]["countdown"] == 2
    finally:
        get_redis().delete(dlq_key)

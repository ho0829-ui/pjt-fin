from __future__ import annotations

import secrets

import pytest
from django.db import IntegrityError, transaction

from apps.accounts.models import User
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.common.time import utc_now
from apps.labs.models import Experiment, ExperimentStatus, ExperimentType, ExperimentTypeKey
from apps.recommendations.models import (
    InterestGoal,
    InterestLevel,
    InterestProfile,
    ItemSimilarity,
    RecommendationContext,
    RecommendationLog,
)


def _make_experiment(slug: str = "cpu-scheduling") -> Experiment:
    building, _ = Building.objects.get_or_create(
        slug="os",
        defaults={
            "kind": BuildingKind.LAB,
            "name": "운영체제 연구동",
            "status": BuildingStatus.OPEN,
            "map_slot": "os",
            "color": "#F28C38",
        },
    )
    exp_type, _ = ExperimentType.objects.get_or_create(
        key=ExperimentTypeKey.CPU_SCHEDULER,
        defaults={"name": "CPU 스케줄러", "config_schema": {}},
    )
    return Experiment.objects.create(
        slug=slug,
        building=building,
        type=exp_type,
        title=f"실험 {slug}",
        status=ExperimentStatus.PUBLISHED,
    )


@pytest.mark.django_db
def test_interest_profile_and_similarity_and_log_constraints() -> None:
    user = User.objects.create_user(
        email="rec-model@example.com",
        password=secrets.token_urlsafe(12),
        nickname="recmodel",
    )
    profile = InterestProfile.objects.create(
        user=user,
        preferred_buildings=["os"],
        goal=InterestGoal.FUNDAMENTALS,
        level=InterestLevel.BEGINNER,
        weights={"building_boost": {"os": 1.2}},
    )
    assert profile.pk == user.pk
    assert InterestProfile._meta.db_table == "interest_profiles"

    exp_a = _make_experiment("exp-a")
    exp_b = _make_experiment("exp-b")

    sim = ItemSimilarity.objects.create(
        source_experiment=exp_a,
        target_experiment=exp_b,
        score=0.75,
        computed_at=utc_now(),
    )
    assert sim.score == 0.75

    # Self-similarity rejected by CheckConstraint
    with pytest.raises(IntegrityError), transaction.atomic():
        ItemSimilarity.objects.create(
            source_experiment=exp_a,
            target_experiment=exp_a,
            score=1.0,
            computed_at=utc_now(),
        )

    # Duplicate (source, target) rejected by UniqueConstraint
    with pytest.raises(IntegrityError), transaction.atomic():
        ItemSimilarity.objects.create(
            source_experiment=exp_a,
            target_experiment=exp_b,
            score=0.5,
            computed_at=utc_now(),
        )

    log = RecommendationLog.objects.create(
        user=None,
        experiment=exp_a,
        context=RecommendationContext.HOME,
        source_experiment=None,
        rank=1,
        score=0.8,
        reason="처음 시작하기 좋은 입문 실험이에요",
        signals={"cold_start": {"intro": 1.0}},
    )
    assert log.clicked_at is None
    assert log.created_at is not None

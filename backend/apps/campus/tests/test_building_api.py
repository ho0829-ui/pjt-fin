from __future__ import annotations

import secrets
from typing import Any

import pytest
from django.db import transaction
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tokens import issue_access_token
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.common.cache import cache_off_key, invalidate
from apps.common.redis import get_redis
from apps.labs.models import (
    Concept,
    Experiment,
    ExperimentConcept,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
)


def _seed_building_with_experiments() -> tuple[Building, Experiment, Experiment]:
    building = Building.objects.create(
        slug="os",
        kind=BuildingKind.LAB,
        name="운영체제 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-1",
        theme="engine_room",
        color="#F28C38",
        sort_order=1,
    )
    cpu_type = ExperimentType.objects.create(
        key=ExperimentTypeKey.CPU_SCHEDULER,
        name="CPU 스케줄러",
        config_schema={"type": "object"},
        version=1,
    )
    panel_type = ExperimentType.objects.create(
        key=ExperimentTypeKey.PANEL,
        name="단계 카드",
        config_schema={"type": "object"},
        version=1,
    )
    c_proc = Concept.objects.create(slug="process", name="프로세스", building=building)

    exp_b = Experiment.objects.create(
        slug="z-second",
        building=building,
        type=panel_type,
        title="두 번째 실험",
        is_flagship=False,
        difficulty=1,
        status=ExperimentStatus.PUBLISHED,
        sort_order=10,
    )
    exp_a = Experiment.objects.create(
        slug="cpu-scheduling",
        building=building,
        type=cpu_type,
        title="CPU 스케줄링 실험실",
        is_flagship=True,
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
        sort_order=1,
    )
    Experiment.objects.create(
        slug="a-tie-order",
        building=building,
        type=panel_type,
        title="동일 정렬순서 A",
        is_flagship=False,
        difficulty=3,
        status=ExperimentStatus.PUBLISHED,
        sort_order=10,
    )
    Experiment.objects.create(
        slug="hidden-draft",
        building=building,
        type=panel_type,
        title="비공개 초안",
        is_flagship=False,
        difficulty=1,
        status=ExperimentStatus.DRAFT,
        sort_order=0,
    )
    ExperimentConcept.objects.create(experiment=exp_a, concept=c_proc)
    return building, exp_a, exp_b


@pytest.mark.django_db
def test_building_detail_returns_published_experiments_ordered_and_identical_for_logged_in() -> (
    None
):
    _seed_building_with_experiments()
    client = APIClient()

    # Logged-in request runs FIRST (before cache is populated) so comparison proves
    # non-personalization rather than reading an anonymous cache entry.
    user = User.objects.create_user(
        email="bldgviewer@example.com",
        password=secrets.token_urlsafe(12),
        nickname="bldgviewer",
    )
    token, _ = issue_access_token(user)
    res_auth = client.get("/api/v1/buildings/os", HTTP_AUTHORIZATION=f"Bearer {token}")
    assert res_auth.status_code == 200

    res = client.get("/api/v1/buildings/os")
    assert res.status_code == 200
    body = res.json()
    assert body["meta"] == {}
    data = body["data"]
    assert data["slug"] == "os"
    assert data["kind"] == "lab"
    assert data["status"] == "open"
    assert [e["slug"] for e in data["experiments"]] == [
        "cpu-scheduling",
        "a-tie-order",
        "z-second",
    ]
    first = data["experiments"][0]
    assert first["title"] == "CPU 스케줄링 실험실"
    assert first["type_key"] == "cpu_scheduler"
    assert first["is_flagship"] is True
    assert first["difficulty"] == 2
    assert first["concepts"] == [
        {"id": first["concepts"][0]["id"], "slug": "process", "name": "프로세스"}
    ]
    assert res_auth.json()["data"] == data


@pytest.mark.django_db
def test_building_detail_not_found_and_method_not_allowed() -> None:
    client = APIClient()

    res_404 = client.get("/api/v1/buildings/does-not-exist")
    assert res_404.status_code == 404
    assert res_404.json()["error"]["code"] == "NOT_FOUND"

    res_405 = client.post("/api/v1/buildings/os", {}, format="json")
    assert res_405.status_code == 405
    assert res_405.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.django_db
def test_building_detail_cache_hit_cache_off_and_on_commit_invalidate(
    django_assert_num_queries: Any,
    django_capture_on_commit_callbacks: Any,
) -> None:
    building, _, _ = _seed_building_with_experiments()
    client = APIClient()

    # First call populates Redis cache
    first = client.get("/api/v1/buildings/os")
    assert first.status_code == 200
    assert first.json()["data"]["name"] == "운영체제 연구동"

    # Second call hits cache with 0 DB queries
    with django_assert_num_queries(0):
        second = client.get("/api/v1/buildings/os")
    assert second.status_code == 200
    assert second.json()["data"]["name"] == "운영체제 연구동"

    # Update DB without invalidation -> cached value still returned
    Building.objects.filter(pk=building.pk).update(name="운영체제 연구동 v2")
    with django_assert_num_queries(0):
        cached = client.get("/api/v1/buildings/os")
    assert cached.json()["data"]["name"] == "운영체제 연구동"

    # Control-room cache_off bypasses cache and reads fresh DB value
    get_redis().set(cache_off_key(), "1", ex=30)
    bypassed = client.get("/api/v1/buildings/os")
    assert bypassed.status_code == 200
    assert bypassed.json()["data"]["name"] == "운영체제 연구동 v2"
    get_redis().delete(cache_off_key())

    # Still old cached entry until invalidate runs on commit
    with django_assert_num_queries(0):
        still_old = client.get("/api/v1/buildings/os")
    assert still_old.json()["data"]["name"] == "운영체제 연구동"

    with django_capture_on_commit_callbacks(execute=True):
        with transaction.atomic():
            Building.objects.filter(pk=building.pk).update(name="운영체제 연구동 v3")
            transaction.on_commit(invalidate)

    refreshed = client.get("/api/v1/buildings/os")
    assert refreshed.status_code == 200
    assert refreshed.json()["data"]["name"] == "운영체제 연구동 v3"

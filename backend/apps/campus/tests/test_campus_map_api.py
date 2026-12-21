from __future__ import annotations

import secrets
from typing import Any

import pytest
from django.contrib.admin.sites import AdminSite
from django.db import transaction
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.campus.admin import BuildingAdmin
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.common.cache import cache_off_key
from apps.common.redis import get_redis, rkey

EXPECTED_BUILDING_FIELDS = {
    "id",
    "slug",
    "kind",
    "name",
    "status",
    "map_slot",
    "theme",
    "module_key",
    "color",
    "sort_order",
}


def _seed_buildings() -> None:
    Building.objects.create(
        slug="interview-hall",
        kind=BuildingKind.FACILITY,
        name="모의 면접장",
        status=BuildingStatus.CONSTRUCTION,
        map_slot="facility-7",
        module_key="interview_hall",
        color="#A69E92",
        sort_order=12,
    )
    Building.objects.create(
        slug="network",
        kind=BuildingKind.LAB,
        name="네트워크 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-2",
        theme="harbor_post_office",
        color="#3B8BEB",
        sort_order=2,
    )
    Building.objects.create(
        slug="os",
        kind=BuildingKind.LAB,
        name="운영체제 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-1",
        theme="engine_room",
        color="#F28C38",
        sort_order=1,
    )
    Building.objects.create(
        slug="arch",
        kind=BuildingKind.LAB,
        name="컴퓨터구조 연구동",
        status=BuildingStatus.PLANNED,
        map_slot="lab-5",
        color="#788DA4",
        sort_order=5,
    )
    Building.objects.create(
        slug="b-tie",
        kind=BuildingKind.FACILITY,
        name="동일 정렬 B",
        status=BuildingStatus.OPEN,
        map_slot="facility-3",
        module_key="my_lab",
        color="#DDE6F0",
        sort_order=5,
    )
    # 같은 sort_order(5)인 arch·b-tie 뒤에 aa-tie를 넣는다.
    # 삽입 순서가 아니라 slug로 정렬해야 한다.
    Building.objects.create(
        slug="aa-tie",
        kind=BuildingKind.FACILITY,
        name="동일 정렬 A",
        status=BuildingStatus.OPEN,
        map_slot="facility-4",
        module_key="library",
        color="#DDE6F0",
        sort_order=5,
    )


def _public_cache_keys(scope: str | None = None) -> list[str]:
    prefix = rkey("cache", scope) if scope else rkey("cache")
    return sorted(get_redis().scan_iter(match=f"{prefix}:*", count=200))


@pytest.mark.django_db
def test_campus_map_returns_sorted_buildings_with_exact_fields_and_statuses() -> None:
    _seed_buildings()
    client = APIClient()

    res = client.get("/api/v1/campus/map")
    assert res.status_code == 200
    body = res.json()
    assert body["meta"] == {}
    buildings = body["data"]["buildings"]

    # sort_order asc, tie broken by slug asc; includes open, planned, construction
    assert [b["slug"] for b in buildings] == [
        "os",
        "network",
        "aa-tie",
        "arch",
        "b-tie",
        "interview-hall",
    ]
    for item in buildings:
        assert set(item.keys()) == EXPECTED_BUILDING_FIELDS

    by_slug = {b["slug"]: b for b in buildings}
    assert by_slug["os"]["kind"] == "lab"
    assert by_slug["os"]["status"] == "open"
    assert by_slug["os"]["theme"] == "engine_room"
    assert by_slug["os"]["module_key"] is None
    assert by_slug["arch"]["status"] == "planned"
    assert by_slug["interview-hall"]["status"] == "construction"
    assert by_slug["interview-hall"]["module_key"] == "interview_hall"


@pytest.mark.django_db
def test_campus_map_returns_empty_list_when_no_buildings() -> None:
    res = APIClient().get("/api/v1/campus/map")
    assert res.status_code == 200
    assert res.json() == {"data": {"buildings": []}, "meta": {}}


@pytest.mark.django_db
def test_campus_map_ignores_authorization_header_including_invalid_token() -> None:
    _seed_buildings()
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer invalid.{secrets.token_urlsafe(12)}.sig")

    res = client.get("/api/v1/campus/map")
    assert res.status_code == 200
    assert len(res.json()["data"]["buildings"]) == 6


@pytest.mark.django_db
def test_campus_map_methods_405_public_cache_hit_and_cache_off_bypass(
    django_assert_num_queries: Any,
) -> None:
    _seed_buildings()
    client = APIClient()

    assert client.post("/api/v1/campus/map").status_code == 405
    assert client.put("/api/v1/campus/map").status_code == 405

    # First GET populates cache
    first = client.get("/api/v1/campus/map")
    assert first.status_code == 200
    assert len(first.json()["data"]["buildings"]) == 6

    # Cached under the `campus` scope: exactly one `cache:campus:*` key, none in other scopes
    assert len(_public_cache_keys("campus")) == 1
    assert _public_cache_keys() == _public_cache_keys("campus")

    # Second GET hits Redis public cache -> 0 DB queries
    with django_assert_num_queries(0):
        second = client.get("/api/v1/campus/map")
    assert second.status_code == 200
    assert second.json() == first.json()

    # Enabling cache_off bypasses Redis cache and queries DB again
    get_redis().set(cache_off_key(), "1", ex=30)
    with django_assert_num_queries(1):
        bypassed = client.get("/api/v1/campus/map")
    assert bypassed.status_code == 200
    assert bypassed.json() == first.json()


@pytest.mark.django_db
def test_admin_save_of_building_invalidates_campus_map_cache_on_commit(
    django_assert_num_queries: Any,
    django_capture_on_commit_callbacks: Any,
) -> None:
    _seed_buildings()
    client = APIClient()

    first = client.get("/api/v1/campus/map")
    assert first.status_code == 200
    assert len(_public_cache_keys("campus")) == 1
    with django_assert_num_queries(0):
        cached = client.get("/api/v1/campus/map")
    assert cached.json() == first.json()

    building = Building.objects.get(slug="arch")
    model_admin = BuildingAdmin(Building, AdminSite())
    req = RequestFactory().post("/django-admin/campus/building/")
    with django_capture_on_commit_callbacks(execute=True):
        with transaction.atomic():
            building.name = "컴퓨터구조 연구동(관리자 수정)"
            building.status = BuildingStatus.CONSTRUCTION
            model_admin.save_model(req, building, form=None, change=True)

    assert _public_cache_keys("campus") == []

    refreshed = client.get("/api/v1/campus/map")
    assert refreshed.status_code == 200
    by_slug = {b["slug"]: b for b in refreshed.json()["data"]["buildings"]}
    assert by_slug["arch"]["name"] == "컴퓨터구조 연구동(관리자 수정)"
    assert by_slug["arch"]["status"] == "construction"


@pytest.mark.django_db
def test_admin_delete_of_building_invalidates_campus_map_cache_on_commit(
    django_capture_on_commit_callbacks: Any,
) -> None:
    _seed_buildings()
    client = APIClient()

    assert len(client.get("/api/v1/campus/map").json()["data"]["buildings"]) == 6
    assert len(_public_cache_keys("campus")) == 1

    model_admin = BuildingAdmin(Building, AdminSite())
    req = RequestFactory().post("/django-admin/campus/building/")
    with django_capture_on_commit_callbacks(execute=True):
        with transaction.atomic():
            model_admin.delete_model(req, Building.objects.get(slug="aa-tie"))

    assert _public_cache_keys("campus") == []
    slugs = [b["slug"] for b in client.get("/api/v1/campus/map").json()["data"]["buildings"]]
    assert "aa-tie" not in slugs
    assert len(slugs) == 5

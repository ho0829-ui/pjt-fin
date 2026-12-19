from __future__ import annotations

import secrets

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.services import issue_access_token
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.recommendations.models import InterestProfile


def _seed_buildings() -> None:
    specs = [
        ("os", BuildingKind.LAB, BuildingStatus.OPEN, "운영체제 연구동", "#F28C38"),
        ("network", BuildingKind.LAB, BuildingStatus.OPEN, "네트워크 연구동", "#3B8BEB"),
        ("db", BuildingKind.LAB, BuildingStatus.OPEN, "데이터베이스 연구동", "#2FB57A"),
        ("ds", BuildingKind.LAB, BuildingStatus.OPEN, "자료구조 연구동", "#9B6BE8"),
        ("arch", BuildingKind.LAB, BuildingStatus.PLANNED, "컴퓨터구조 연구동", "#788DA4"),
        ("library", BuildingKind.FACILITY, BuildingStatus.OPEN, "도서관", "#D8BC8E"),
    ]
    for slug, kind, status, name, color in specs:
        Building.objects.get_or_create(
            slug=slug,
            defaults={
                "kind": kind,
                "status": status,
                "name": name,
                "map_slot": slug,
                "color": color,
            },
        )


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    token, _ = issue_access_token(user)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


@pytest.mark.django_db
def test_put_me_interests_create_replace_dedupe_and_ignore_weights() -> None:
    _seed_buildings()
    user = User.objects.create_user(
        email="interest@example.com",
        password=secrets.token_urlsafe(12),
        nickname="intuser",
    )
    client = _auth_client(user)

    res = client.put(
        "/api/v1/me/interests",
        {
            "preferred_buildings": ["os", "network", "os"],
            "goal": "interview",
            "level": "beginner",
            "weights": {"building_boost": {"os": 99.0}},
        },
        format="json",
    )
    assert res.status_code == 200
    body = res.json()
    assert body["meta"] == {}
    data = body["data"]
    assert data["preferred_buildings"] == ["os", "network"]
    assert data["goal"] == "interview"
    assert data["level"] == "beginner"
    assert "weights" not in data
    assert "updated_at" in data

    profile = InterestProfile.objects.get(user=user)
    assert profile.weights == {"building_boost": {"os": 1.2, "network": 1.2}}

    # Replace with empty preferred_buildings & different goal/level
    res2 = client.put(
        "/api/v1/me/interests",
        {
            "preferred_buildings": [],
            "goal": "project",
            "level": "advanced",
        },
        format="json",
    )
    assert res2.status_code == 200
    assert res2.json()["data"]["preferred_buildings"] == []
    assert res2.json()["data"]["goal"] == "project"
    assert res2.json()["data"]["level"] == "advanced"

    profile.refresh_from_db()
    assert profile.weights == {"building_boost": {}}


@pytest.mark.django_db
def test_put_me_interests_requires_auth_and_rejects_guest() -> None:
    _seed_buildings()
    anon = APIClient()
    res = anon.put(
        "/api/v1/me/interests",
        {"preferred_buildings": ["os"], "goal": "fundamentals", "level": "intermediate"},
        format="json",
    )
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "AUTH_REQUIRED"

    guest = APIClient()
    guest.credentials(HTTP_AUTHORIZATION=f"Bearer {secrets.token_urlsafe(16)}")
    res_guest = guest.put(
        "/api/v1/me/interests",
        {"preferred_buildings": ["os"], "goal": "fundamentals", "level": "intermediate"},
        format="json",
    )
    assert res_guest.status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize(
    "payload",
    [
        {"preferred_buildings": ["nonexistent"], "goal": "interview", "level": "beginner"},
        {"preferred_buildings": ["library"], "goal": "interview", "level": "beginner"},
        {"preferred_buildings": ["arch"], "goal": "interview", "level": "beginner"},
        {
            "preferred_buildings": ["os", "network", "db", "ds", "os"],
            "goal": "interview",
            "level": "beginner",
        },
        {"preferred_buildings": ["os"], "goal": "unknown", "level": "beginner"},
        {"preferred_buildings": ["os"], "goal": "interview", "level": "expert"},
    ],
)
def test_put_me_interests_validation_errors(payload: dict[str, object]) -> None:
    _seed_buildings()
    user = User.objects.create_user(
        email="invalid-int@example.com",
        password=secrets.token_urlsafe(12),
        nickname="invint",
    )
    client = _auth_client(user)
    res = client.put("/api/v1/me/interests", payload, format="json")
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_FAILED"

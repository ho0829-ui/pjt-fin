from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tokens import issue_access_token
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.labs.models import (
    Experiment,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
)
from apps.quizzes.models import (
    AttemptContext,
    ExperimentProgress,
    ProgressStatus,
    Question,
    QuestionKind,
    QuestionSource,
    QuizAttempt,
)


def _auth_headers(user: User) -> dict[str, str]:
    token, _ = issue_access_token(user)
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def _seed_two_buildings_and_users() -> dict[str, Any]:
    b_os = Building.objects.create(
        slug="os",
        kind=BuildingKind.LAB,
        name="운영체제 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-1",
        theme="engine_room",
        color="#F28C38",
        sort_order=1,
    )
    b_net = Building.objects.create(
        slug="network",
        kind=BuildingKind.LAB,
        name="네트워크 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-2",
        theme="harbor_post_office",
        color="#3B8BEB",
        sort_order=2,
    )
    cpu_type = ExperimentType.objects.create(
        key=ExperimentTypeKey.CPU_SCHEDULER,
        name="CPU 스케줄러",
        config_schema={"type": "object"},
        version=1,
    )
    url_type = ExperimentType.objects.create(
        key=ExperimentTypeKey.URL_JOURNEY,
        name="URL 여정",
        config_schema={"type": "object"},
        version=1,
    )
    exp_os = Experiment.objects.create(
        slug="cpu-scheduling",
        building=b_os,
        type=cpu_type,
        title="CPU 스케줄링 실험실",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    exp_net = Experiment.objects.create(
        slug="url-journey",
        building=b_net,
        type=url_type,
        title="URL 여정 실험실",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    q_os = Question.objects.create(
        experiment=exp_os,
        key="q1",
        kind=QuestionKind.PREDICT,
        body="OS 문제",
        choices=["RR", "SJF"],
        answer="RR",
        hints=["h1", "h2", "h3"],
        explanation="OS 해설",
        source=QuestionSource.CONTENT,
        verified=True,
    )
    q_net = Question.objects.create(
        experiment=exp_net,
        key="q1",
        kind=QuestionKind.OX,
        body="네트워크 문제",
        answer=True,
        hints=["h1", "h2", "h3"],
        explanation="네트워크 해설",
        source=QuestionSource.CONTENT,
        verified=True,
    )
    alice = User.objects.create_user(
        email="alice@example.com",
        password=secrets.token_urlsafe(12),
        nickname="alice",
    )
    bob = User.objects.create_user(
        email="bob@example.com",
        password=secrets.token_urlsafe(12),
        nickname="bob",
    )
    return {
        "exp_os": exp_os,
        "exp_net": exp_net,
        "q_os": q_os,
        "q_net": q_net,
        "alice": alice,
        "bob": bob,
    }


@pytest.mark.django_db
def test_me_progress_and_attempts_require_auth_and_reject_guest() -> None:
    client = APIClient()
    guest_tok = secrets.token_hex(24)

    for url in ("/api/v1/me/progress", "/api/v1/me/attempts"):
        res_anon = client.get(url)
        assert res_anon.status_code == 401
        assert res_anon.json()["error"]["code"] == "AUTH_REQUIRED"
        assert res_anon["WWW-Authenticate"] == "Bearer"

        res_guest = client.get(url, HTTP_AUTHORIZATION=f"Bearer {guest_tok}")
        assert res_guest.status_code == 401
        assert res_guest.json()["error"]["code"] == "AUTH_REQUIRED"


@pytest.mark.django_db
def test_me_progress_excludes_last_state_filters_by_building_and_isolates_users() -> None:
    s = _seed_two_buildings_and_users()
    now = timezone.now()

    ExperimentProgress.objects.create(
        user=s["alice"],
        experiment=s["exp_os"],
        status=ProgressStatus.COMPLETED,
        best_score=100,
        attempts=2,
        last_state={"type": "cpu_scheduler", "t": 5},
        last_visited_at=now,
    )
    ExperimentProgress.objects.create(
        user=s["alice"],
        experiment=s["exp_net"],
        status=ProgressStatus.IN_PROGRESS,
        best_score=50,
        attempts=1,
        last_state={"type": "url_journey", "t": 1},
        last_visited_at=now - timedelta(minutes=5),
    )
    ExperimentProgress.objects.create(
        user=s["bob"],
        experiment=s["exp_os"],
        status=ProgressStatus.IN_PROGRESS,
        best_score=0,
        attempts=1,
        last_visited_at=now,
    )

    client = APIClient()
    headers = _auth_headers(s["alice"])

    res_all = client.get("/api/v1/me/progress", **headers)
    assert res_all.status_code == 200
    assert res_all.json()["meta"] == {}
    items = res_all.json()["data"]["progress"]
    assert [i["experiment_slug"] for i in items] == ["cpu-scheduling", "url-journey"]
    for item in items:
        assert "last_state" not in item
        assert set(item.keys()) == {
            "experiment_id",
            "experiment_slug",
            "building_slug",
            "status",
            "best_score",
            "attempts",
            "last_visited_at",
            "concept_slugs",
        }

    # Filter by building_slug
    res_os = client.get("/api/v1/me/progress?building_slug=os", **headers)
    assert res_os.status_code == 200
    assert [i["experiment_slug"] for i in res_os.json()["data"]["progress"]] == ["cpu-scheduling"]

    # Empty building_slug -> 400
    res_empty = client.get("/api/v1/me/progress?building_slug=", **headers)
    assert res_empty.status_code == 400
    assert res_empty.json()["error"]["code"] == "VALIDATION_FAILED"

    # Method restriction 405
    assert client.post("/api/v1/me/progress", {}, format="json", **headers).status_code == 405


@pytest.mark.django_db
def test_me_attempts_cursor_pagination_filters_and_user_isolation() -> None:
    s = _seed_two_buildings_and_users()
    base = timezone.now() - timedelta(minutes=10)

    a1 = QuizAttempt.objects.create(
        user=s["alice"],
        question=s["q_os"],
        context=AttemptContext.EXPERIMENT,
        answer="SJF",
        is_correct=False,
        hint_level=0,
        elapsed_ms=1000,
    )
    a2 = QuizAttempt.objects.create(
        user=s["alice"],
        question=s["q_os"],
        context=AttemptContext.EXPERIMENT,
        answer="RR",
        is_correct=True,
        hint_level=1,
        elapsed_ms=2000,
    )
    a3 = QuizAttempt.objects.create(
        user=s["alice"],
        question=s["q_net"],
        context=AttemptContext.REVIEW,
        answer=True,
        is_correct=True,
        hint_level=0,
        elapsed_ms=1500,
    )
    # Bob's attempt must NEVER appear in Alice's list
    bob_attempt = QuizAttempt.objects.create(
        user=s["bob"],
        question=s["q_os"],
        context=AttemptContext.EXPERIMENT,
        answer="RR",
        is_correct=True,
        hint_level=0,
    )
    # Distinct timestamps to assert newest-first ordering deterministically
    QuizAttempt.objects.filter(pk=a1.pk).update(created_at=base + timedelta(seconds=10))
    QuizAttempt.objects.filter(pk=a2.pk).update(created_at=base + timedelta(seconds=20))
    QuizAttempt.objects.filter(pk=a3.pk).update(created_at=base + timedelta(seconds=30))
    QuizAttempt.objects.filter(pk=bob_attempt.pk).update(created_at=base + timedelta(seconds=40))

    client = APIClient()
    headers = _auth_headers(s["alice"])

    # Page 1 (limit=2) -> a3, a2 + next_cursor
    p1 = client.get("/api/v1/me/attempts?limit=2", **headers)
    assert p1.status_code == 200
    body1 = p1.json()
    assert [row["id"] for row in body1["data"]["attempts"]] == [a3.id, a2.id]
    assert body1["data"]["attempts"][0]["experiment_slug"] == "url-journey"
    assert body1["data"]["attempts"][0]["building_slug"] == "network"
    assert body1["data"]["attempts"][0]["question_key"] == "q1"
    next_cursor = body1["meta"]["next_cursor"]
    assert isinstance(next_cursor, str) and len(next_cursor) > 0

    # Page 2 -> a1 + next_cursor=None
    p2 = client.get(f"/api/v1/me/attempts?limit=2&cursor={next_cursor}", **headers)
    assert p2.status_code == 200
    body2 = p2.json()
    assert [row["id"] for row in body2["data"]["attempts"]] == [a1.id]
    assert body2["meta"]["next_cursor"] is None

    # Bob's id never appeared
    all_ids = [r["id"] for r in body1["data"]["attempts"] + body2["data"]["attempts"]]
    assert bob_attempt.id not in all_ids

    # Filters: experiment_slug & is_correct
    res_exp = client.get("/api/v1/me/attempts?experiment_slug=cpu-scheduling", **headers)
    assert res_exp.status_code == 200
    assert [r["id"] for r in res_exp.json()["data"]["attempts"]] == [a2.id, a1.id]

    res_wrong = client.get("/api/v1/me/attempts?is_correct=false", **headers)
    assert res_wrong.status_code == 200
    assert [r["id"] for r in res_wrong.json()["data"]["attempts"]] == [a1.id]

    res_both = client.get(
        "/api/v1/me/attempts?experiment_slug=cpu-scheduling&is_correct=true",
        **headers,
    )
    assert res_both.status_code == 200
    assert [r["id"] for r in res_both.json()["data"]["attempts"]] == [a2.id]

    # Invalid cursor, invalid limit, invalid is_correct, empty experiment_slug -> 400
    for bad_url in (
        "/api/v1/me/attempts?cursor=!!!not-base64!!!",
        "/api/v1/me/attempts?limit=0",
        "/api/v1/me/attempts?limit=101",
        "/api/v1/me/attempts?is_correct=maybe",
        "/api/v1/me/attempts?experiment_slug=",
    ):
        res_bad = client.get(bad_url, **headers)
        assert res_bad.status_code == 400
        assert res_bad.json()["error"]["code"] == "VALIDATION_FAILED"

    # Method restriction 405
    assert client.post("/api/v1/me/attempts", {}, format="json", **headers).status_code == 405


@pytest.mark.django_db
def test_me_progress_excludes_draft_experiments_and_restores_on_republish() -> None:
    s = _seed_two_buildings_and_users()
    exp_os: Experiment = s["exp_os"]
    exp_net: Experiment = s["exp_net"]
    now = timezone.now()

    ExperimentProgress.objects.create(
        user=s["alice"],
        experiment=exp_os,
        status=ProgressStatus.COMPLETED,
        best_score=100,
        attempts=2,
        last_visited_at=now,
    )
    ExperimentProgress.objects.create(
        user=s["alice"],
        experiment=exp_net,
        status=ProgressStatus.IN_PROGRESS,
        best_score=50,
        attempts=1,
        last_visited_at=now - timedelta(minutes=1),
    )

    client = APIClient()
    headers = _auth_headers(s["alice"])

    res_pub = client.get("/api/v1/me/progress", **headers)
    assert res_pub.status_code == 200
    assert [i["experiment_slug"] for i in res_pub.json()["data"]["progress"]] == [
        "cpu-scheduling",
        "url-journey",
    ]

    # Demote to draft -> hidden from /me/progress (consistent with /experiments/{slug}/progress 404)
    Experiment.objects.filter(pk=exp_os.pk).update(status=ExperimentStatus.DRAFT)
    res_draft = client.get("/api/v1/me/progress", **headers)
    assert res_draft.status_code == 200
    assert [i["experiment_slug"] for i in res_draft.json()["data"]["progress"]] == ["url-journey"]

    # Re-publish -> preserved progress row reappears intact
    Experiment.objects.filter(pk=exp_os.pk).update(status=ExperimentStatus.PUBLISHED)
    res_restored = client.get("/api/v1/me/progress", **headers)
    assert res_restored.status_code == 200
    items = res_restored.json()["data"]["progress"]
    assert [i["experiment_slug"] for i in items] == ["cpu-scheduling", "url-journey"]
    assert items[0]["status"] == "completed"
    assert items[0]["best_score"] == 100
    assert items[0]["attempts"] == 2

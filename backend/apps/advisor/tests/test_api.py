from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from datetime import time as dtime

import pytest
from rest_framework.test import APIClient

from apps.advisor.models import Assignment, AssignmentKind, AssignmentStatus, ReviewSchedule
from apps.advisor.tests.helpers import (
    DEFAULT_CPU_CONFIG,
    auth_headers,
    make_user,
    seed_lab_fixture,
)
from apps.common.redis import get_redis, rkey
from apps.common.time import service_date, service_timezone, utc_now
from apps.labs.models import (
    Concept,
    ConceptOrigin,
    Experiment,
    ExperimentConcept,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
)
from apps.quizzes.models import Question, QuestionConcept, QuestionKind, QuestionSource


def _guest_headers() -> dict[str, str]:
    token = secrets.token_urlsafe(24)
    get_redis().hset(
        rkey("guest", token),
        mapping={"guest_id": "11111111-1111-4111-8111-111111111111", "nickname": "게스트"},
    )
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


@pytest.mark.django_db
def test_advisor_endpoints_require_login_and_reject_guests_with_401() -> None:
    client = APIClient()
    guest = _guest_headers()

    for method, path in (
        ("get", "/api/v1/advisor/assignments"),
        ("get", "/api/v1/advisor/assignments/1"),
        ("patch", "/api/v1/advisor/assignments/1"),
        ("get", "/api/v1/advisor/reviews/today"),
    ):
        res_anon = getattr(client, method)(
            path, {"status": "done"} if method == "patch" else None, format="json"
        )
        assert res_anon.status_code == 401
        assert res_anon.json()["error"]["code"] == "AUTH_REQUIRED"

        res_guest = getattr(client, method)(
            path,
            {"status": "done"} if method == "patch" else None,
            format="json",
            **guest,
        )
        assert res_guest.status_code == 401
        assert res_guest.json()["error"]["code"] == "AUTH_REQUIRED"


@pytest.mark.django_db
def test_unverified_user_reads_return_200_empty() -> None:
    user = make_user(verified=False)
    client = APIClient()

    res_list = client.get("/api/v1/advisor/assignments", **auth_headers(user))
    assert res_list.status_code == 200
    assert res_list.json()["data"] == {"assignments": []}
    assert res_list.json()["meta"] == {"next_cursor": None}

    res_reviews = client.get("/api/v1/advisor/reviews/today", **auth_headers(user))
    assert res_reviews.status_code == 200
    assert res_reviews.json()["data"]["total"] == 0
    assert res_reviews.json()["data"]["reviews"] == []


@pytest.mark.django_db
def test_assignments_list_cursor_pagination_status_filter_and_isolation() -> None:
    owner = make_user(verified=True)
    other = make_user(verified=True)
    suite = seed_lab_fixture()
    client = APIClient()

    now = utc_now()
    a1 = Assignment.objects.create(
        user=owner,
        experiment=suite["experiment"],
        kind=AssignmentKind.MISCONCEPTION_LAB,
        simulator_config=DEFAULT_CPU_CONFIG,
        misconception_id="m1",
        misconception="오개념 1",
        reason="이유 1",
        status=AssignmentStatus.ASSIGNED,
        due_at=now + timedelta(days=2),
    )
    a2 = Assignment.objects.create(
        user=owner,
        experiment=suite["experiment"],
        kind=AssignmentKind.MISCONCEPTION_LAB,
        simulator_config=DEFAULT_CPU_CONFIG,
        misconception_id="m2",
        misconception="오개념 2",
        reason="이유 2",
        status=AssignmentStatus.DONE,
        due_at=now + timedelta(days=2),
    )
    a3 = Assignment.objects.create(
        user=owner,
        experiment=suite["experiment"],
        kind=AssignmentKind.MISCONCEPTION_LAB,
        simulator_config=DEFAULT_CPU_CONFIG,
        misconception_id="m3",
        misconception="오개념 3",
        reason="이유 3",
        status=AssignmentStatus.EXPIRED,
        due_at=now - timedelta(days=1),
    )
    # Other user's assignment must never appear.
    Assignment.objects.create(
        user=other,
        experiment=suite["experiment"],
        kind=AssignmentKind.MISCONCEPTION_LAB,
        simulator_config=DEFAULT_CPU_CONFIG,
        misconception_id="m-other",
        misconception="남의 오개념",
        reason="남의 이유",
        status=AssignmentStatus.ASSIGNED,
        due_at=now + timedelta(days=2),
    )

    # Cursor pagination: limit=2 -> page 1 (a3, a2), page 2 (a1)
    p1 = client.get("/api/v1/advisor/assignments?limit=2", **auth_headers(owner))
    assert p1.status_code == 200
    body1 = p1.json()
    assert [item["id"] for item in body1["data"]["assignments"]] == [a3.id, a2.id]
    cursor = body1["meta"]["next_cursor"]
    assert cursor is not None

    p2 = client.get(f"/api/v1/advisor/assignments?limit=2&cursor={cursor}", **auth_headers(owner))
    assert p2.status_code == 200
    body2 = p2.json()
    assert [item["id"] for item in body2["data"]["assignments"]] == [a1.id]
    assert body2["meta"]["next_cursor"] is None

    # Status filter
    res_assigned = client.get("/api/v1/advisor/assignments?status=assigned", **auth_headers(owner))
    assert res_assigned.status_code == 200
    assert [item["id"] for item in res_assigned.json()["data"]["assignments"]] == [a1.id]

    res_done = client.get("/api/v1/advisor/assignments?status=done", **auth_headers(owner))
    assert res_done.status_code == 200
    assert [item["id"] for item in res_done.json()["data"]["assignments"]] == [a2.id]

    # Invalid status -> 400
    res_bad_status = client.get("/api/v1/advisor/assignments?status=invalid", **auth_headers(owner))
    assert res_bad_status.status_code == 400
    assert res_bad_status.json()["error"]["code"] == "VALIDATION_FAILED"

    # Repeated status parameter -> 400 (N7)
    res_dup_status = client.get(
        "/api/v1/advisor/assignments?status=done&status=assigned", **auth_headers(owner)
    )
    assert res_dup_status.status_code == 400
    assert res_dup_status.json()["error"]["code"] == "VALIDATION_FAILED"

    # Invalid cursor -> 400
    res_bad_cursor = client.get("/api/v1/advisor/assignments?cursor=!!!bad", **auth_headers(owner))
    assert res_bad_cursor.status_code == 400
    assert res_bad_cursor.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.django_db
def test_assignment_detail_questions_isolation_and_draft_handling() -> None:
    owner = make_user(verified=True)
    other = make_user(verified=True)
    suite = seed_lab_fixture()
    exp: Experiment = suite["experiment"]

    # Create 6 verified questions + 1 unverified question for the misconception.
    for idx in range(2, 8):
        Question.objects.create(
            experiment=exp,
            key=f"q{idx}",
            kind=QuestionKind.CHOICE,
            body=f"확인 문제 {idx}",
            choices=["A", "B"],
            answer="A",
            explanation="비밀 해설",
            hints=["비밀 힌트"],
            misconception="rr-always-faster",
            source=QuestionSource.CONTENT,
            verified=True,
        )
    Question.objects.create(
        experiment=exp,
        key="q-unverified",
        kind=QuestionKind.OX,
        body="미검증 문제",
        choices=None,
        answer=True,
        misconception="rr-always-faster",
        source=QuestionSource.AI_GENERATED,
        verified=False,
    )

    assignment = Assignment.objects.create(
        user=owner,
        experiment=exp,
        kind=AssignmentKind.MISCONCEPTION_LAB,
        simulator_config={**DEFAULT_CPU_CONFIG, "quantum": 1},
        misconception_id="rr-always-faster",
        misconception="RR이 항상 SJF보다 평균 대기 시간이 짧다",
        reason="직접 돌려 확인해 봐요.",
        status=AssignmentStatus.ASSIGNED,
        due_at=utc_now() + timedelta(days=3),
    )

    client = APIClient()
    res = client.get(f"/api/v1/advisor/assignments/{assignment.id}", **auth_headers(owner))
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["id"] == assignment.id
    assert data["simulator_config"] == {**DEFAULT_CPU_CONFIG, "quantum": 1}
    assert data["misconception_id"] == "rr-always-faster"
    assert len(data["questions"]) == 5
    for q in data["questions"]:
        assert q["context"] == "advisor"
        assert "answer" not in q
        assert "explanation" not in q
        assert "hints" not in q
        assert q["key"] != "q-unverified"

    # Other user and missing id -> 404
    res_other = client.get(f"/api/v1/advisor/assignments/{assignment.id}", **auth_headers(other))
    assert res_other.status_code == 404
    assert res_other.json()["error"]["code"] == "NOT_FOUND"

    res_missing = client.get("/api/v1/advisor/assignments/9999999", **auth_headers(owner))
    assert res_missing.status_code == 404

    # If experiment reverts to draft, it is excluded from list and returns 404 on detail/PATCH (N7).
    exp.status = ExperimentStatus.DRAFT
    exp.save(update_fields=["status", "updated_at"])

    res_draft_list = client.get("/api/v1/advisor/assignments", **auth_headers(owner))
    assert res_draft_list.status_code == 200
    assert res_draft_list.json()["data"]["assignments"] == []

    res_draft_detail = client.get(
        f"/api/v1/advisor/assignments/{assignment.id}", **auth_headers(owner)
    )
    assert res_draft_detail.status_code == 404
    assert res_draft_detail.json()["error"]["code"] == "NOT_FOUND"

    res_draft_patch = client.patch(
        f"/api/v1/advisor/assignments/{assignment.id}",
        {"status": "done"},
        format="json",
        **auth_headers(owner),
    )
    assert res_draft_patch.status_code == 404
    assert res_draft_patch.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.django_db
def test_patch_assignment_done_idempotent_validation_and_isolation() -> None:
    owner = make_user(verified=True)
    other = make_user(verified=True)
    suite = seed_lab_fixture()

    assigned_task = Assignment.objects.create(
        user=owner,
        experiment=suite["experiment"],
        kind=AssignmentKind.MISCONCEPTION_LAB,
        simulator_config=DEFAULT_CPU_CONFIG,
        misconception_id="m1",
        misconception="오개념",
        reason="이유",
        status=AssignmentStatus.ASSIGNED,
    )
    expired_task = Assignment.objects.create(
        user=owner,
        experiment=suite["experiment"],
        kind=AssignmentKind.MISCONCEPTION_LAB,
        simulator_config=DEFAULT_CPU_CONFIG,
        misconception_id="m2",
        misconception="오개념 2",
        reason="이유 2",
        status=AssignmentStatus.EXPIRED,
    )

    client = APIClient()

    # Invalid values -> 400
    for bad_payload in (
        {"status": "assigned"},
        {"status": "expired"},
        {"status": ""},
        {"status": None},
        {},
    ):
        res_bad = client.patch(
            f"/api/v1/advisor/assignments/{assigned_task.id}",
            bad_payload,
            format="json",
            **auth_headers(owner),
        )
        assert res_bad.status_code == 400
        assert res_bad.json()["error"]["code"] == "VALIDATION_FAILED"

    # Other user / missing id -> 404
    res_other = client.patch(
        f"/api/v1/advisor/assignments/{assigned_task.id}",
        {"status": "done"},
        format="json",
        **auth_headers(other),
    )
    assert res_other.status_code == 404
    res_missing = client.patch(
        "/api/v1/advisor/assignments/9999999",
        {"status": "done"},
        format="json",
        **auth_headers(owner),
    )
    assert res_missing.status_code == 404

    # assigned -> done
    res_done = client.patch(
        f"/api/v1/advisor/assignments/{assigned_task.id}",
        {"status": "done"},
        format="json",
        **auth_headers(owner),
    )
    assert res_done.status_code == 200
    assert res_done.json()["data"]["status"] == "done"
    first_updated_at = res_done.json()["data"]["updated_at"]

    # Idempotent repeat PATCH -> 200 without altering updated_at
    res_repeat = client.patch(
        f"/api/v1/advisor/assignments/{assigned_task.id}",
        {"status": "done"},
        format="json",
        **auth_headers(owner),
    )
    assert res_repeat.status_code == 200
    assert res_repeat.json()["data"]["status"] == "done"
    assert res_repeat.json()["data"]["updated_at"] == first_updated_at

    # expired -> done also allowed
    res_exp_done = client.patch(
        f"/api/v1/advisor/assignments/{expired_task.id}",
        {"status": "done"},
        format="json",
        **auth_headers(owner),
    )
    assert res_exp_done.status_code == 200
    assert res_exp_done.json()["data"]["status"] == "done"


@pytest.mark.django_db
def test_today_reviews_kst_boundary_limits_and_isolation() -> None:
    owner = make_user(verified=True)
    other = make_user(verified=True)
    suite = seed_lab_fixture()
    building = suite["building"]
    exp_type = suite["exp_type"]
    concept_overdue: Concept = suite["concept"]

    # Add 4 more experiments (total 5) + 1 cache_toggle + 1 draft for concept_overdue.
    for idx in range(2, 6):
        exp = Experiment.objects.create(
            slug=f"extra-exp-{idx}",
            building=building,
            type=exp_type,
            title=f"추가 실험 {idx}",
            config=DEFAULT_CPU_CONFIG,
            status=ExperimentStatus.PUBLISHED,
            sort_order=idx,
        )
        ExperimentConcept.objects.create(experiment=exp, concept=concept_overdue)
    cache_type, _ = ExperimentType.objects.get_or_create(
        key=ExperimentTypeKey.CACHE_TOGGLE,
        defaults={"name": "Cache Toggle", "config_schema": {}, "version": 1},
    )
    cache_exp = Experiment.objects.create(
        slug="cache-toggle-exp",
        building=building,
        type=cache_type,
        title="캐시 토글",
        config={},
        status=ExperimentStatus.PUBLISHED,
        sort_order=0,
    )
    ExperimentConcept.objects.create(experiment=cache_exp, concept=concept_overdue)

    # Add 4 more verified questions (total 5) for concept_overdue.
    for idx in range(2, 6):
        q = Question.objects.create(
            experiment=suite["experiment"],
            key=f"rq{idx}",
            kind=QuestionKind.OX,
            body=f"복습 문제 {idx}",
            choices=None,
            answer=True,
            source=QuestionSource.CONTENT,
            verified=True,
        )
        QuestionConcept.objects.create(question=q, concept=concept_overdue)

    # Concept without building (nullable in v2 D53) due later today KST.
    concept_today = Concept.objects.create(
        slug="general-cs-concept",
        name="일반 CS 개념",
        building=None,
        origin=ConceptOrigin.COLLECTED,
    )
    concept_tomorrow = Concept.objects.create(
        slug="tomorrow-concept",
        name="내일 복습 개념",
        building=building,
        origin=ConceptOrigin.CONTENT,
    )

    tz = service_timezone()
    today_kst = service_date()
    start_today = datetime.combine(today_kst, dtime.min, tzinfo=tz)
    start_tomorrow = datetime.combine(today_kst + timedelta(days=1), dtime.min, tzinfo=tz)

    ReviewSchedule.objects.create(
        user=owner,
        concept=concept_overdue,
        next_review_at=start_today - timedelta(hours=2),
        interval_days=1,
        ease=2.3,
        streak=0,
    )
    ReviewSchedule.objects.create(
        user=owner,
        concept=concept_today,
        next_review_at=start_tomorrow - timedelta(minutes=1),
        interval_days=3,
        ease=2.5,
        streak=2,
    )
    # Exactly at tomorrow 00:00 KST -> excluded!
    ReviewSchedule.objects.create(
        user=owner,
        concept=concept_tomorrow,
        next_review_at=start_tomorrow,
        interval_days=3,
        ease=2.5,
        streak=2,
    )
    # Other user's due review -> excluded!
    ReviewSchedule.objects.create(
        user=other,
        concept=concept_overdue,
        next_review_at=start_today - timedelta(hours=1),
        interval_days=1,
        ease=2.5,
        streak=1,
    )

    client = APIClient()
    res = client.get("/api/v1/advisor/reviews/today", **auth_headers(owner))
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["service_date"] == today_kst.isoformat()
    assert data["total"] == 2
    assert len(data["reviews"]) == 2

    first_item = data["reviews"][0]
    assert first_item["concept_id"] == concept_overdue.id
    assert first_item["overdue"] is True
    assert first_item["building_slug"] == building.slug
    assert len(first_item["experiments"]) == 3
    assert all(e["type_key"] != ExperimentTypeKey.CACHE_TOGGLE for e in first_item["experiments"])
    assert len(first_item["questions"]) == 3
    assert all(q["context"] == "review" for q in first_item["questions"])
    assert all("answer" not in q for q in first_item["questions"])

    second_item = data["reviews"][1]
    assert second_item["concept_id"] == concept_today.id
    assert second_item["overdue"] is False
    assert second_item["building_slug"] is None


@pytest.mark.django_db
def test_today_reviews_caps_at_100_while_reporting_full_total() -> None:
    user = make_user(verified=True)
    tz = service_timezone()
    today_kst = service_date()
    due_base = datetime.combine(today_kst, dtime.min, tzinfo=tz) - timedelta(hours=1)

    concepts = Concept.objects.bulk_create(
        [
            Concept(
                slug=f"bulk-concept-{i:03d}",
                name=f"개념 {i}",
                origin=ConceptOrigin.COLLECTED,
            )
            for i in range(105)
        ]
    )
    ReviewSchedule.objects.bulk_create(
        [
            ReviewSchedule(
                user=user,
                concept=c,
                next_review_at=due_base + timedelta(seconds=i),
                interval_days=1,
                ease=2.5,
                streak=1,
            )
            for i, c in enumerate(concepts)
        ]
    )

    client = APIClient()
    res = client.get("/api/v1/advisor/reviews/today", **auth_headers(user))
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["total"] == 105
    assert len(data["reviews"]) == 100

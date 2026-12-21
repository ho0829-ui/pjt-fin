from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest import mock

import pytest
from django.apps import apps as django_apps
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tokens import issue_access_token
from apps.advisor.models import ReviewSchedule
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.conference.models import Follow
from apps.labs.models import (
    Concept,
    Experiment,
    ExperimentConcept,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
)
from apps.lounge.models import Post, PostCategory
from apps.quizzes import services as quiz_services
from apps.quizzes.models import (
    ExperimentProgress,
    ProgressStatus,
    Question,
    QuestionConcept,
    QuestionKind,
    QuestionSource,
    QuizAttempt,
)

URL = "/api/v1/me/lab"
# 2026-12-21 12:00 KST
NOW = datetime(2026, 12, 21, 3, 0, tzinfo=UTC)


def _auth(user: User) -> dict[str, str]:
    token, _ = issue_access_token(user)
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def _user(email: str, nickname: str) -> User:
    return User.objects.create_user(
        email=email, password=secrets.token_urlsafe(12), nickname=nickname
    )


def _building(
    slug: str, *, kind: str = BuildingKind.LAB, status: str = BuildingStatus.OPEN, order: int = 1
) -> Building:
    return Building.objects.create(
        slug=slug,
        kind=kind,
        name=f"{slug} 건물",
        status=status,
        map_slot=f"slot-{slug}",
        color="#888888",
        sort_order=order,
    )


def _exp_type() -> ExperimentType:
    obj, _ = ExperimentType.objects.get_or_create(
        key=ExperimentTypeKey.CPU_SCHEDULER,
        defaults={"name": "CPU", "config_schema": {"type": "object"}, "version": 1},
    )
    return obj


def _experiment(slug: str, building: Building, *, published: bool = True) -> Experiment:
    return Experiment.objects.create(
        slug=slug,
        building=building,
        type=_exp_type(),
        title=f"{slug} 실험",
        difficulty=1,
        status=ExperimentStatus.PUBLISHED if published else ExperimentStatus.DRAFT,
    )


def _question(exp: Experiment, key: str, concepts: list[Concept]) -> Question:
    q = Question.objects.create(
        experiment=exp,
        key=key,
        kind=QuestionKind.OX,
        body=f"{key} 문제",
        answer=True,
        hints=["h1", "h2", "h3"],
        explanation="해설",
        source=QuestionSource.CONTENT,
        verified=True,
    )
    for c in concepts:
        QuestionConcept.objects.create(question=q, concept=c)
    return q


def _attempt(user: User, q: Question, *, correct: bool, at: datetime) -> QuizAttempt:
    a = QuizAttempt.objects.create(user=user, question=q, answer=correct, is_correct=correct)
    QuizAttempt.objects.filter(pk=a.pk).update(created_at=at)
    return a


def _progress(
    user: User, exp: Experiment, status: str, *, visited: datetime | None, score: int | None = None
) -> ExperimentProgress:
    return ExperimentProgress.objects.create(
        user=user, experiment=exp, status=status, last_visited_at=visited, best_score=score
    )


@pytest.mark.django_db
def test_requires_login_and_rejects_guest_token() -> None:
    client = APIClient()
    res = client.get(URL)
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "AUTH_REQUIRED"
    res = client.get(URL, HTTP_AUTHORIZATION=f"Bearer {secrets.token_hex(24)}")
    assert res.status_code == 401


@pytest.mark.django_db
def test_empty_summary_shape() -> None:
    user = _user("empty@example.com", "빈연구원")
    _building("os", order=1)
    res = APIClient().get(URL, **_auth(user))
    assert res.status_code == 200
    body = res.json()
    assert body["meta"] == {}
    assert body["data"] == {
        "progress": {
            "overall": {"completed": 0, "total": 0, "percent": 0},
            "buildings": [
                {"slug": "os", "name": "os 건물", "completed": 0, "total": 0, "percent": 0}
            ],
        },
        "recent_experiments": [],
        "weak_concepts": [],
        "due_reviews_count": 0,
        "posts_count": 0,
        "following_count": 0,
        "followers_count": 0,
    }


@pytest.mark.django_db
def test_progress_counts_published_open_labs_only_and_rounds() -> None:
    user = _user("p@example.com", "진척")
    other = _user("o@example.com", "남연구원")
    net = _building("network", order=2)
    os_b = _building("os", order=1)
    _building("ds", order=3)  # 실험 0개 → 0%
    _building("arch", status=BuildingStatus.PLANNED, order=4)
    lib = _building("library", kind=BuildingKind.FACILITY, order=5)

    os_exps = [_experiment(f"os-{i}", os_b) for i in range(3)]
    draft = _experiment("os-draft", os_b, published=False)
    net_exp = _experiment("net-1", net)
    _experiment("lib-1", lib)

    _progress(user, os_exps[0], ProgressStatus.COMPLETED, visited=NOW)
    _progress(user, os_exps[1], ProgressStatus.COMPLETED, visited=NOW)
    _progress(user, os_exps[2], ProgressStatus.IN_PROGRESS, visited=NOW)
    _progress(user, draft, ProgressStatus.COMPLETED, visited=NOW)
    _progress(other, net_exp, ProgressStatus.COMPLETED, visited=NOW)

    data = APIClient().get(URL, **_auth(user)).json()["data"]["progress"]
    assert [b["slug"] for b in data["buildings"]] == ["os", "network", "ds"]
    os_row, net_row, ds_row = data["buildings"]
    assert (os_row["completed"], os_row["total"], os_row["percent"]) == (2, 3, 67)
    assert (net_row["completed"], net_row["total"], net_row["percent"]) == (0, 1, 0)
    assert (ds_row["completed"], ds_row["total"], ds_row["percent"]) == (0, 0, 0)
    assert data["overall"] == {"completed": 2, "total": 4, "percent": 50}


def test_percent_rounds_half_up() -> None:
    assert quiz_services._percent(1, 8) == 13  # 12.5
    assert quiz_services._percent(1, 3) == 33
    assert quiz_services._percent(0, 0) == 0
    assert quiz_services._percent(5, 5) == 100


@pytest.mark.django_db
def test_recent_experiments_latest_five_published_only() -> None:
    user = _user("r@example.com", "최근")
    other = _user("r2@example.com", "남2")
    b = _building("os")
    exps = [_experiment(f"e{i}", b) for i in range(7)]
    for i, e in enumerate(exps[:6]):
        _progress(user, e, ProgressStatus.IN_PROGRESS, visited=NOW - timedelta(hours=i))
    _progress(user, exps[6], ProgressStatus.NOT_STARTED, visited=None)
    draft = _experiment("draft", b, published=False)
    _progress(user, draft, ProgressStatus.IN_PROGRESS, visited=NOW + timedelta(hours=1))
    _progress(other, exps[6], ProgressStatus.COMPLETED, visited=NOW + timedelta(hours=2))
    ExperimentProgress.objects.filter(user=user, experiment=exps[0]).update(
        status=ProgressStatus.COMPLETED, best_score=67
    )

    rows = APIClient().get(URL, **_auth(user)).json()["data"]["recent_experiments"]
    assert [r["slug"] for r in rows] == ["e0", "e1", "e2", "e3", "e4"]
    assert rows[0]["title"] == "e0 실험"
    assert rows[0]["building_slug"] == "os"
    assert rows[0]["status"] == "completed"
    assert rows[0]["best_score"] == 67
    assert rows[1]["best_score"] is None


@pytest.mark.django_db
def test_weak_concepts_window_correction_order_and_limit() -> None:
    user = _user("w@example.com", "약점")
    other = _user("w2@example.com", "남3")
    b = _building("os")
    exp = _experiment("cpu", b)
    concepts = [Concept.objects.create(slug=f"c{i}", name=f"개념{i}", building=b) for i in range(7)]
    q = [_question(exp, f"q{i}", [concepts[i]]) for i in range(7)]

    # c0: 오답 3번 → 1위
    for h in (1, 2, 3):
        _attempt(user, q[0], correct=False, at=NOW - timedelta(hours=h))
    # c1, c2: 오답 2번씩 → 최근 오답이 더 늦은 c2가 앞
    _attempt(user, q[1], correct=False, at=NOW - timedelta(days=2))
    _attempt(user, q[1], correct=False, at=NOW - timedelta(days=3))
    _attempt(user, q[2], correct=False, at=NOW - timedelta(days=1))
    _attempt(user, q[2], correct=False, at=NOW - timedelta(days=4))
    # c3: 오답 뒤에 맞힘 → 제외 / 맞힌 뒤 다시 틀림 → 그 오답만 남음
    _attempt(user, q[3], correct=False, at=NOW - timedelta(days=5))
    _attempt(user, q[3], correct=True, at=NOW - timedelta(days=4))
    _attempt(user, q[3], correct=False, at=NOW - timedelta(days=3, hours=12))
    # c4: 30일 경계 밖 → 제외, 경계 안 1번 → 남음
    _attempt(user, q[4], correct=False, at=NOW - timedelta(days=30, seconds=1))
    _attempt(user, q[4], correct=False, at=NOW - timedelta(days=29))
    # c5, c6: 1번씩 → 상한 5개 밖으로 밀림(c5는 c6보다 최근)
    _attempt(user, q[5], correct=False, at=NOW - timedelta(days=6))
    _attempt(user, q[6], correct=False, at=NOW - timedelta(days=7))
    # 남의 오답은 섞이지 않음
    for _ in range(5):
        _attempt(other, q[6], correct=False, at=NOW - timedelta(hours=1))

    rows = quiz_services._weak_concepts(user, now=NOW)
    assert [(r["slug"], r["wrong_count"]) for r in rows] == [
        ("c0", 3),
        ("c2", 2),
        ("c1", 2),
        ("c3", 1),
        ("c5", 1),
    ]
    assert rows[0]["name"] == "개념0"
    assert rows[0]["last_wrong_at"] == NOW - timedelta(hours=1)


@pytest.mark.django_db
def test_weak_concepts_in_api_response() -> None:
    user = _user("wa@example.com", "약점api")
    b = _building("os")
    exp = _experiment("cpu", b)
    c = Concept.objects.create(slug="round-robin", name="라운드 로빈", building=b)
    q = _question(exp, "q1", [c])
    _attempt(user, q, correct=False, at=datetime.now(UTC) - timedelta(minutes=5))
    rows = APIClient().get(URL, **_auth(user)).json()["data"]["weak_concepts"]
    assert [(r["slug"], r["name"], r["wrong_count"]) for r in rows] == [
        ("round-robin", "라운드 로빈", 1)
    ]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("kst_time", "expected"),
    [
        # 2026-12-21 23:59 KST → 내일 0시(12-22 00:00 KST) 전까지
        (datetime(2026, 12, 21, 14, 59, tzinfo=UTC), 2),
        # 2026-12-22 00:00 KST → 12-23 00:00 KST 전까지
        (datetime(2026, 12, 21, 15, 0, tzinfo=UTC), 3),
    ],
)
def test_due_reviews_count_uses_kst_day_boundary(kst_time: datetime, expected: int) -> None:
    user = _user("d@example.com", "복습")
    other = _user("d2@example.com", "남4")
    b = _building("os")
    cs = [Concept.objects.create(slug=f"r{i}", name=f"복습{i}", building=b) for i in range(4)]
    # 12-21 10:00 KST, 12-21 23:59:59 KST, 12-22 00:00 KST, 12-23 00:00 KST
    times = [
        datetime(2026, 12, 21, 1, 0, tzinfo=UTC),
        datetime(2026, 12, 21, 14, 59, 59, tzinfo=UTC),
        datetime(2026, 12, 21, 15, 0, tzinfo=UTC),
        datetime(2026, 12, 22, 15, 0, tzinfo=UTC),
    ]
    for c, t in zip(cs, times, strict=True):
        ReviewSchedule.objects.create(user=user, concept=c, next_review_at=t)
    ReviewSchedule.objects.create(user=other, concept=cs[0], next_review_at=times[0])

    summary = quiz_services.get_my_lab_summary(user=user, now=kst_time)
    assert summary["due_reviews_count"] == expected


@pytest.mark.django_db
def test_community_counts_exclude_deleted_posts_and_other_users() -> None:
    me = _user("me@example.com", "나연구원")
    a = _user("a@example.com", "가연구원")
    c = _user("c@example.com", "다연구원")
    Post.objects.create(user=me, category=PostCategory.FREE, title="글1", body="본문")
    Post.objects.create(user=me, category=PostCategory.QUESTION, title="글2", body="본문")
    Post.objects.create(
        user=me, category=PostCategory.FREE, title="삭제", body="본문", deleted_at=NOW
    )
    Post.objects.create(user=a, category=PostCategory.FREE, title="남의 글", body="본문")
    Follow.objects.create(follower=me, following=a)
    Follow.objects.create(follower=a, following=me)
    Follow.objects.create(follower=c, following=me)
    Follow.objects.create(follower=a, following=c)

    data = APIClient().get(URL, **_auth(me)).json()["data"]
    assert data["posts_count"] == 2
    assert data["following_count"] == 1
    assert data["followers_count"] == 2


@pytest.mark.django_db
def test_missing_other_app_models_count_as_zero() -> None:
    me = _user("m@example.com", "모델없음")
    with mock.patch.object(django_apps, "get_model", side_effect=LookupError("missing")):
        summary = quiz_services.get_my_lab_summary(user=me, now=NOW)
    assert summary["due_reviews_count"] == 0
    assert summary["posts_count"] == 0
    assert summary["following_count"] == 0
    assert summary["followers_count"] == 0


def _seed_many(user: User, n: int) -> None:
    b = _building(f"lab{n}", order=n)
    for i in range(n):
        e = _experiment(f"x{n}-{i}", b)
        c = Concept.objects.create(slug=f"k{n}-{i}", name=f"개념{i}", building=b)
        ExperimentConcept.objects.create(experiment=e, concept=c)
        qq = _question(e, "q", [c])
        _progress(user, e, ProgressStatus.COMPLETED, visited=NOW - timedelta(minutes=i))
        _attempt(user, qq, correct=False, at=datetime.now(UTC) - timedelta(minutes=i + 1))


@pytest.mark.django_db
def test_query_count_does_not_grow_with_data() -> None:
    user = _user("q@example.com", "쿼리")
    client = APIClient()
    headers = _auth(user)
    _seed_many(user, 2)
    with CaptureQueriesContext(connection) as small:
        assert client.get(URL, **headers).status_code == 200
    _seed_many(user, 6)
    with CaptureQueriesContext(connection) as large:
        assert client.get(URL, **headers).status_code == 200
    assert len(large) == len(small)
    assert len(large) <= 12


@pytest.mark.django_db
def test_me_progress_includes_sorted_concept_slugs_without_n_plus_one(
    django_assert_max_num_queries: Any,
) -> None:
    user = _user("cs@example.com", "개념")
    b = _building("os")
    e1 = _experiment("cpu", b)
    e2 = _experiment("mem", b)
    for slug in ("sjf", "fcfs"):
        c = Concept.objects.create(slug=slug, name=slug, building=b)
        ExperimentConcept.objects.create(experiment=e1, concept=c)
    _progress(user, e1, ProgressStatus.IN_PROGRESS, visited=NOW)
    _progress(user, e2, ProgressStatus.IN_PROGRESS, visited=NOW - timedelta(hours=1))
    for i in range(5):
        _progress(user, _experiment(f"more{i}", b), ProgressStatus.IN_PROGRESS, visited=None)

    client = APIClient()
    headers = _auth(user)
    with django_assert_max_num_queries(6):
        res = client.get("/api/v1/me/progress", **headers)
    assert res.status_code == 200
    items = {i["experiment_slug"]: i for i in res.json()["data"]["progress"]}
    assert items["cpu"]["concept_slugs"] == ["fcfs", "sjf"]
    assert items["mem"]["concept_slugs"] == []
    assert "last_state" not in items["cpu"]


@pytest.mark.django_db
def test_schema_lists_me_lab_and_concept_slugs() -> None:
    res = APIClient().get("/api/schema/", {"format": "json"})
    assert res.status_code == 200
    schema = res.json()
    assert "/api/v1/me/lab" in schema["paths"]
    comps = schema["components"]["schemas"]
    assert "concept_slugs" in comps["MyProgressItem"]["properties"]
    summary = comps["MyLabSummary"]["properties"]
    for key in (
        "progress",
        "recent_experiments",
        "weak_concepts",
        "due_reviews_count",
        "posts_count",
        "following_count",
        "followers_count",
    ):
        assert key in summary

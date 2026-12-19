from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any

import pytest
from django.apps import apps as django_apps
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.services import issue_access_token
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.common.redis import get_redis, rkey
from apps.labs.models import (
    Concept,
    ConceptPrerequisite,
    Experiment,
    ExperimentConcept,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
)
from apps.quizzes.models import (
    AttemptContext,
    ExperimentProgress,
    ProgressStatus,
    Question,
    QuestionConcept,
    QuestionKind,
    QuizAttempt,
)
from apps.recommendations.models import (
    InterestGoal,
    InterestLevel,
    InterestProfile,
    ItemSimilarity,
    RecommendationLog,
)


def _seed_campus() -> dict[str, Any]:
    os_bldg, _ = Building.objects.get_or_create(
        slug="os",
        defaults={
            "kind": BuildingKind.LAB,
            "status": BuildingStatus.OPEN,
            "name": "운영체제 연구동",
            "map_slot": "os",
            "color": "#F28C38",
        },
    )
    net_bldg, _ = Building.objects.get_or_create(
        slug="network",
        defaults={
            "kind": BuildingKind.LAB,
            "status": BuildingStatus.OPEN,
            "name": "네트워크 연구동",
            "map_slot": "network",
            "color": "#3B8BEB",
        },
    )
    db_bldg, _ = Building.objects.get_or_create(
        slug="db",
        defaults={
            "kind": BuildingKind.LAB,
            "status": BuildingStatus.OPEN,
            "name": "데이터베이스 연구동",
            "map_slot": "db",
            "color": "#2FB57A",
        },
    )
    ds_bldg, _ = Building.objects.get_or_create(
        slug="ds",
        defaults={
            "kind": BuildingKind.LAB,
            "status": BuildingStatus.OPEN,
            "name": "자료구조 연구동",
            "map_slot": "ds",
            "color": "#9B6BE8",
        },
    )

    types: dict[str, ExperimentType] = {}
    for key, name in [
        (ExperimentTypeKey.CPU_SCHEDULER, "CPU Scheduler"),
        (ExperimentTypeKey.URL_JOURNEY, "URL Journey"),
        (ExperimentTypeKey.DB_INDEX, "DB Index"),
        (ExperimentTypeKey.HASH_TABLE, "Hash Table"),
        (ExperimentTypeKey.CACHE_TOGGLE, "Cache Toggle"),
        (ExperimentTypeKey.PANEL, "Panel"),
    ]:
        t, _ = ExperimentType.objects.get_or_create(key=key, defaults={"name": name})
        types[key] = t

    return {
        "buildings": {"os": os_bldg, "network": net_bldg, "db": db_bldg, "ds": ds_bldg},
        "types": types,
    }


def _make_user(prefix: str) -> User:
    suffix = secrets.token_hex(4)
    return User.objects.create_user(
        email=f"{prefix}-{suffix}@example.com",
        password=secrets.token_urlsafe(12),
        nickname=f"{prefix[:6]}{suffix[:4]}",
    )


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    token, _ = issue_access_token(user)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def _clear_anon_rl(ip: str = "127.0.0.1") -> None:
    get_redis().delete(rkey("rl", "recommend_anon", ip))


@pytest.fixture(autouse=True)
def _cleanup_default_rl_key() -> Any:
    _clear_anon_rl("127.0.0.1")
    yield
    _clear_anon_rl("127.0.0.1")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "query",
    [
        "",
        "context=invalid",
        "context=result",
        "context=post",
        "context=post&post=abc",
        "context=post&post=0",
        "context=post&post=-5",
        "context=home&limit=0",
        "context=home&limit=11",
        "context=home&limit=abc",
        "context=home&limit=-1",
    ],
)
def test_get_recommendations_query_validation_400(query: str) -> None:
    client = APIClient()
    url = f"/api/v1/recommendations?{query}" if query else "/api/v1/recommendations"
    res = client.get(url)
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.django_db
def test_get_recommendations_result_missing_or_draft_experiment_404() -> None:
    seeded = _seed_campus()
    Experiment.objects.create(
        slug="draft-exp",
        building=seeded["buildings"]["os"],
        type=seeded["types"][ExperimentTypeKey.CPU_SCHEDULER],
        title="초안 실험",
        status=ExperimentStatus.DRAFT,
    )
    client = APIClient()

    res_missing = client.get("/api/v1/recommendations?context=result&experiment=no-such-exp")
    assert res_missing.status_code == 404
    assert res_missing.json()["error"]["code"] == "NOT_FOUND"

    res_draft = client.get("/api/v1/recommendations?context=result&experiment=draft-exp")
    assert res_draft.status_code == 404
    assert res_draft.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.django_db
def test_get_recommendations_default_limit_6_response_format_and_anon_logs() -> None:
    seeded = _seed_campus()
    b = seeded["buildings"]
    t = seeded["types"]

    # Create 8 published experiments + 1 draft + 1 cache_toggle
    for idx in range(8):
        b_key = ["os", "network", "db", "ds"][idx % 4]
        Experiment.objects.create(
            slug=f"exp-{idx}",
            building=b[b_key],
            type=t[ExperimentTypeKey.CPU_SCHEDULER],
            title=f"실험 {idx}",
            difficulty=(idx % 3) + 1,
            is_flagship=(idx < 2),
            status=ExperimentStatus.PUBLISHED,
        )
    Experiment.objects.create(
        slug="hidden-draft",
        building=b["os"],
        type=t[ExperimentTypeKey.CPU_SCHEDULER],
        title="초안",
        status=ExperimentStatus.DRAFT,
    )
    Experiment.objects.create(
        slug="control-cache-demo",
        building=b["os"],
        type=t[ExperimentTypeKey.CACHE_TOGGLE],
        title="관제실 시연",
        status=ExperimentStatus.PUBLISHED,
    )

    client = APIClient()
    res = client.get("/api/v1/recommendations?context=home")
    assert res.status_code == 200
    assert res["Cache-Control"] == "no-store"

    body = res.json()
    assert body["meta"] == {}
    recs = body["data"]["recommendations"]
    assert len(recs) == 6

    returned_slugs = set()
    for rank, item in enumerate(recs, start=1):
        # S14 §5 exact shape: score & signals must NOT be exposed
        assert set(item.keys()) == {"log_id", "rank", "reason", "experiment"}
        assert "score" not in item
        assert "signals" not in item
        assert item["rank"] == rank
        assert isinstance(item["reason"], str) and item["reason"] != ""
        exp_obj = item["experiment"]
        assert set(exp_obj.keys()) == {
            "slug",
            "title",
            "building_slug",
            "type_key",
            "difficulty",
            "is_flagship",
        }
        returned_slugs.add(exp_obj["slug"])

    assert "hidden-draft" not in returned_slugs
    assert "control-cache-demo" not in returned_slugs

    logs = list(RecommendationLog.objects.order_by("rank"))
    assert len(logs) == 6
    assert all(log.user_id is None for log in logs)
    assert all(log.context == "home" for log in logs)
    assert all(log.source_experiment_id is None for log in logs)
    assert [log.rank for log in logs] == [1, 2, 3, 4, 5, 6]
    assert all("cold_start" in log.signals for log in logs)


@pytest.mark.django_db
def test_get_recommendations_empty_candidates_creates_no_logs() -> None:
    seeded = _seed_campus()
    Experiment.objects.create(
        slug="only-cache-toggle",
        building=seeded["buildings"]["os"],
        type=seeded["types"][ExperimentTypeKey.CACHE_TOGGLE],
        title="관제실 시연",
        status=ExperimentStatus.PUBLISHED,
    )
    client = APIClient()
    res = client.get("/api/v1/recommendations?context=home")
    assert res.status_code == 200
    assert res.json() == {"data": {"recommendations": []}, "meta": {}}
    assert RecommendationLog.objects.count() == 0


@pytest.mark.django_db
def test_get_recommendations_cold_start_interest_and_30d_popularity_boundary() -> None:
    seeded = _seed_campus()
    b = seeded["buildings"]
    t = seeded["types"]

    # Both difficulty=3 with prereqs so intro=0 -> popularity & interest differentiate clearly
    c_pre = Concept.objects.create(slug="pre-c", name="기초")
    c_a = Concept.objects.create(slug="ca", name="개념A")
    c_b = Concept.objects.create(slug="cb", name="개념B")
    c_c = Concept.objects.create(slug="cc", name="개념C")
    for c in (c_a, c_b, c_c):
        ConceptPrerequisite.objects.create(concept=c, prerequisite=c_pre)

    exp_recent_pop = Experiment.objects.create(
        slug="recent-pop",
        building=b["network"],
        type=t[ExperimentTypeKey.URL_JOURNEY],
        title="최근 인기",
        difficulty=3,
        status=ExperimentStatus.PUBLISHED,
    )
    exp_old_pop = Experiment.objects.create(
        slug="old-pop",
        building=b["db"],
        type=t[ExperimentTypeKey.DB_INDEX],
        title="오래된 인기",
        difficulty=3,
        status=ExperimentStatus.PUBLISHED,
    )
    exp_pref = Experiment.objects.create(
        slug="pref-os",
        building=b["os"],
        type=t[ExperimentTypeKey.CPU_SCHEDULER],
        title="관심 연구동",
        difficulty=3,
        status=ExperimentStatus.PUBLISHED,
    )
    ExperimentConcept.objects.create(experiment=exp_recent_pop, concept=c_a)
    ExperimentConcept.objects.create(experiment=exp_old_pop, concept=c_b)
    ExperimentConcept.objects.create(experiment=exp_pref, concept=c_c)

    now = timezone.now()
    other1 = _make_user("pop1")
    other2 = _make_user("pop2")
    other3 = _make_user("pop3")

    # Within 30d: counted
    ExperimentProgress.objects.create(
        user=other1,
        experiment=exp_recent_pop,
        status=ProgressStatus.COMPLETED,
        last_visited_at=now - timedelta(days=30) + timedelta(minutes=1),
    )
    # Older than 30d: excluded
    ExperimentProgress.objects.create(
        user=other2,
        experiment=exp_old_pop,
        status=ProgressStatus.COMPLETED,
        last_visited_at=now - timedelta(days=30) - timedelta(minutes=1),
    )
    # NULL last_visited_at: excluded
    ExperimentProgress.objects.create(
        user=other3,
        experiment=exp_old_pop,
        status=ProgressStatus.COMPLETED,
        last_visited_at=None,
    )

    # New logged-in user with 0 history + preferred building "os" -> cold start
    newbie = _make_user("newbie")
    InterestProfile.objects.create(
        user=newbie,
        preferred_buildings=["os"],
        goal=InterestGoal.INTERVIEW,
        level=InterestLevel.BEGINNER,
        weights={"building_boost": {"os": 1.2}},
    )

    client = _auth_client(newbie)
    res = client.get("/api/v1/recommendations?context=home&limit=3")
    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    # recent-pop gets popular=1.0 -> 0.3; pref-os gets interest=1.0 -> 0.2; old-pop gets 0.0
    assert [r["experiment"]["slug"] for r in recs] == ["recent-pop", "pref-os", "old-pop"]
    assert recs[0]["reason"] == "많은 연구원이 해 본 실험이에요"
    assert recs[1]["reason"] == "관심 있는 운영체제 연구동의 실험이에요"


@pytest.mark.django_db
def test_get_recommendations_personalized_signals_14d_boundary_and_result_context() -> None:
    seeded = _seed_campus()
    b = seeded["buildings"]
    t = seeded["types"]

    c_proc = Concept.objects.create(slug="process", name="프로세스")
    c_sched = Concept.objects.create(slug="cpu-scheduling", name="CPU 스케줄링")
    c_mem = Concept.objects.create(slug="memory", name="가상 메모리")
    c_old = Concept.objects.create(slug="old-weak", name="오래된 개념")
    c_fixed = Concept.objects.create(slug="fixed-weak", name="해결된 개념")
    c_cf = Concept.objects.create(slug="cf-concept", name="협업 개념")
    c_unmet = Concept.objects.create(slug="unmet-pre", name="미달 선행")

    ConceptPrerequisite.objects.create(concept=c_sched, prerequisite=c_proc)
    for c in (c_mem, c_old, c_fixed, c_cf):
        ConceptPrerequisite.objects.create(concept=c, prerequisite=c_unmet)

    exp_src = Experiment.objects.create(
        slug="process-intro",
        building=b["os"],
        type=t[ExperimentTypeKey.CPU_SCHEDULER],
        title="프로세스 기초",
        difficulty=1,
        status=ExperimentStatus.PUBLISHED,
    )
    exp_sched = Experiment.objects.create(
        slug="cpu-sched",
        building=b["os"],
        type=t[ExperimentTypeKey.CPU_SCHEDULER],
        title="CPU 스케줄링",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    exp_mem = Experiment.objects.create(
        slug="virtual-mem",
        building=b["network"],
        type=t[ExperimentTypeKey.URL_JOURNEY],
        title="가상 메모리",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    exp_old = Experiment.objects.create(
        slug="old-exp",
        building=b["db"],
        type=t[ExperimentTypeKey.DB_INDEX],
        title="오래된 오답",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    exp_fixed = Experiment.objects.create(
        slug="fixed-exp",
        building=b["ds"],
        type=t[ExperimentTypeKey.HASH_TABLE],
        title="해결된 오답",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    exp_cf = Experiment.objects.create(
        slug="cf-target",
        building=b["db"],
        type=t[ExperimentTypeKey.DB_INDEX],
        title="유사 실험",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )

    ExperimentConcept.objects.create(experiment=exp_src, concept=c_proc)
    ExperimentConcept.objects.create(experiment=exp_sched, concept=c_sched)
    ExperimentConcept.objects.create(experiment=exp_mem, concept=c_mem)
    ExperimentConcept.objects.create(experiment=exp_old, concept=c_old)
    ExperimentConcept.objects.create(experiment=exp_fixed, concept=c_fixed)
    ExperimentConcept.objects.create(experiment=exp_cf, concept=c_cf)

    q_mem = Question.objects.create(
        experiment=exp_mem,
        key="q-mem",
        kind=QuestionKind.OX,
        body="메모리?",
        answer=True,
    )
    q_old = Question.objects.create(
        experiment=exp_old,
        key="q-old",
        kind=QuestionKind.OX,
        body="오래?",
        answer=True,
    )
    q_fixed = Question.objects.create(
        experiment=exp_fixed,
        key="q-fixed",
        kind=QuestionKind.OX,
        body="해결?",
        answer=True,
    )
    QuestionConcept.objects.create(question=q_mem, concept=c_mem)
    QuestionConcept.objects.create(question=q_old, concept=c_old)
    QuestionConcept.objects.create(question=q_fixed, concept=c_fixed)

    user = _make_user("learner")
    now = timezone.now()

    # Completed exp_src -> masters c_proc, excluded from candidates
    ExperimentProgress.objects.create(
        user=user,
        experiment=exp_src,
        status=ProgressStatus.COMPLETED,
        last_visited_at=now - timedelta(hours=1),
    )

    # Recent wrong (14d - 1m ago): included in W
    att_recent = QuizAttempt.objects.create(
        user=user,
        question=q_mem,
        context=AttemptContext.EXPERIMENT,
        answer=False,
        is_correct=False,
    )
    QuizAttempt.objects.filter(pk=att_recent.pk).update(
        created_at=now - timedelta(days=14) + timedelta(minutes=1)
    )

    # Stale wrong (14d + 1m ago): excluded from W
    att_old = QuizAttempt.objects.create(
        user=user,
        question=q_old,
        context=AttemptContext.EXPERIMENT,
        answer=False,
        is_correct=False,
    )
    QuizAttempt.objects.filter(pk=att_old.pk).update(
        created_at=now - timedelta(days=14) - timedelta(minutes=1)
    )

    # Wrong then later correct (in review context): excluded from W
    att_fixed_wrong = QuizAttempt.objects.create(
        user=user,
        question=q_fixed,
        context=AttemptContext.EXPERIMENT,
        answer=False,
        is_correct=False,
    )
    QuizAttempt.objects.filter(pk=att_fixed_wrong.pk).update(created_at=now - timedelta(days=2))
    att_fixed_right = QuizAttempt.objects.create(
        user=user,
        question=q_fixed,
        context=AttemptContext.REVIEW,
        answer=True,
        is_correct=True,
    )
    QuizAttempt.objects.filter(pk=att_fixed_right.pk).update(created_at=now - timedelta(days=1))

    ItemSimilarity.objects.create(
        source_experiment=exp_src,
        target_experiment=exp_cf,
        score=0.9,
        computed_at=now,
    )

    client = _auth_client(user)
    res = client.get("/api/v1/recommendations?context=result&experiment=process-intro&limit=5")
    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    slugs = [r["experiment"]["slug"] for r in recs]

    assert "process-intro" not in slugs
    # Top 3: cpu-sched (prereq 0.35), virtual-mem (misconception 0.30), cf-target (cf 0.18)
    assert slugs[:3] == ["cpu-sched", "virtual-mem", "cf-target"]
    assert recs[0]["reason"] == "프로세스를 끝냈으니 다음은 CPU 스케줄링"
    assert recs[1]["reason"] == "지난 퀴즈에서 틀린 가상 메모리를 다시 다뤄요"
    assert recs[2]["reason"] == "비슷한 연구원들이 다음에 한 실험이에요"

    # Logs check
    logs = {
        log.experiment.slug: log
        for log in RecommendationLog.objects.select_related("experiment").filter(user=user)
    }
    assert logs["cpu-sched"].source_experiment_id == exp_src.id
    assert set(logs["cpu-sched"].signals.keys()) == {"prereq", "misconception", "cf", "follow"}
    assert logs["cpu-sched"].signals["follow"] == 0.0
    assert logs["virtual-mem"].signals["misconception"] == 1.0
    assert logs["old-exp"].signals["misconception"] == 0.0
    assert logs["fixed-exp"].signals["misconception"] == 0.0
    assert logs["cf-target"].signals["cf"] == 0.9


@pytest.mark.django_db
def test_recommendation_clicks_ownership_null_user_idempotent_and_guest_401() -> None:
    seeded = _seed_campus()
    exp = Experiment.objects.create(
        slug="click-exp",
        building=seeded["buildings"]["os"],
        type=seeded["types"][ExperimentTypeKey.CPU_SCHEDULER],
        title="클릭 실험",
        status=ExperimentStatus.PUBLISHED,
    )
    owner = _make_user("owner")
    other = _make_user("other")

    owned_log = RecommendationLog.objects.create(
        user=owner,
        experiment=exp,
        context="home",
        rank=1,
        score=0.5,
        reason="이유",
        signals={"cold_start": {"intro": 1.0}},
    )
    anon_log = RecommendationLog.objects.create(
        user=None,
        experiment=exp,
        context="home",
        rank=1,
        score=0.5,
        reason="이유",
        signals={"cold_start": {"intro": 1.0}},
    )

    # Other user -> 404
    res_other = _auth_client(other).post(f"/api/v1/recommendations/{owned_log.id}/clicks")
    assert res_other.status_code == 404

    # Anonymous on owned log -> 404
    res_anon_owned = APIClient().post(f"/api/v1/recommendations/{owned_log.id}/clicks")
    assert res_anon_owned.status_code == 404

    # Owner first click -> 200, sets clicked_at
    owner_client = _auth_client(owner)
    res_first = owner_client.post(f"/api/v1/recommendations/{owned_log.id}/clicks")
    assert res_first.status_code == 200
    first_ts = res_first.json()["data"]["clicked_at"]
    assert res_first.json()["data"]["log_id"] == owned_log.id
    assert first_ts is not None

    # Owner second click -> 200, preserves original clicked_at (idempotent)
    res_second = owner_client.post(f"/api/v1/recommendations/{owned_log.id}/clicks")
    assert res_second.status_code == 200
    assert res_second.json()["data"]["clicked_at"] == first_ts

    # NULL user log: anonymous can click (empty body) -> 200
    res_anon_null = APIClient().post(f"/api/v1/recommendations/{anon_log.id}/clicks")
    assert res_anon_null.status_code == 200
    assert res_anon_null.json()["data"]["log_id"] == anon_log.id
    assert res_anon_null.json()["data"]["clicked_at"] is not None

    # Missing log_id -> 404
    res_missing = owner_client.post("/api/v1/recommendations/999999/clicks")
    assert res_missing.status_code == 404

    # Guest token (no dot) -> 401
    guest_client = APIClient()
    guest_client.credentials(HTTP_AUTHORIZATION=f"Bearer {secrets.token_hex(16)}")
    res_guest = guest_client.post(f"/api/v1/recommendations/{anon_log.id}/clicks")
    assert res_guest.status_code == 401


@pytest.mark.django_db
def test_get_recommendations_anon_rate_limit_31st_returns_429() -> None:
    seeded = _seed_campus()
    Experiment.objects.create(
        slug="rl-exp",
        building=seeded["buildings"]["os"],
        type=seeded["types"][ExperimentTypeKey.CPU_SCHEDULER],
        title="제한 실험",
        status=ExperimentStatus.PUBLISHED,
    )
    ip = "198.51.100.42"
    _clear_anon_rl(ip)
    try:
        client = APIClient()
        for _ in range(30):
            res = client.get("/api/v1/recommendations?context=home&limit=1", REMOTE_ADDR=ip)
            assert res.status_code == 200
        res_31 = client.get("/api/v1/recommendations?context=home&limit=1", REMOTE_ADDR=ip)
        assert res_31.status_code == 429
        assert res_31.json()["error"]["code"] == "RATE_LIMITED"
        assert "Retry-After" in res_31

        # Logged-in user is not blocked by anonymous IP rate limit
        user = _make_user("authed")
        res_auth = _auth_client(user).get(
            "/api/v1/recommendations?context=home&limit=1",
            REMOTE_ADDR=ip,
        )
        assert res_auth.status_code == 200
    finally:
        _clear_anon_rl(ip)


@pytest.mark.django_db
def test_context_post_missing_model_falls_back_to_cold_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeded = _seed_campus()
    exp = Experiment.objects.create(
        slug="post-fallback-exp",
        building=seeded["buildings"]["os"],
        type=seeded["types"][ExperimentTypeKey.CPU_SCHEDULER],
        title="입문 실험",
        difficulty=1,
        status=ExperimentStatus.PUBLISHED,
    )
    user = _make_user("postmiss")
    # User has history so normally personalized; LookupError must force cold start
    other_exp = Experiment.objects.create(
        slug="done-exp",
        building=seeded["buildings"]["db"],
        type=seeded["types"][ExperimentTypeKey.DB_INDEX],
        title="완료됨",
        status=ExperimentStatus.PUBLISHED,
    )
    ExperimentProgress.objects.create(
        user=user,
        experiment=other_exp,
        status=ProgressStatus.COMPLETED,
        last_visited_at=timezone.now(),
    )

    real_get_model = django_apps.get_model

    def _fake_get_model(app_label: str, model_name: str | None = None, **kwargs: Any) -> Any:
        if app_label == "lounge" and model_name == "Post":
            raise LookupError("lounge app not installed")
        return real_get_model(app_label, model_name, **kwargs)

    monkeypatch.setattr(django_apps, "get_model", _fake_get_model)

    res = _auth_client(user).get("/api/v1/recommendations?context=post&post=999")
    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    assert [r["experiment"]["slug"] for r in recs] == [exp.slug]
    log = RecommendationLog.objects.get(pk=recs[0]["log_id"])
    assert "cold_start" in log.signals
    assert log.source_experiment_id is None


@pytest.mark.django_db
def test_context_post_with_lounge_model_t_present_t_empty_and_deleted_404() -> None:
    seeded = _seed_campus()
    b = seeded["buildings"]
    t = seeded["types"]

    PostModel = django_apps.get_model("lounge", "Post")

    c_first = Concept.objects.create(slug="hash-table", name="해시 테이블")
    c_second = Concept.objects.create(slug="collision", name="충돌")
    c_other = Concept.objects.create(slug="btree", name="B+트리")
    c_pre = Concept.objects.create(slug="unmet", name="선행")
    for c in (c_first, c_second, c_other):
        ConceptPrerequisite.objects.create(concept=c, prerequisite=c_pre)

    exp_hash = Experiment.objects.create(
        slug="hash-exp",
        building=b["ds"],
        type=t[ExperimentTypeKey.HASH_TABLE],
        title="해시 실험",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    exp_db = Experiment.objects.create(
        slug="db-exp",
        building=b["db"],
        type=t[ExperimentTypeKey.DB_INDEX],
        title="DB 실험",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    # Attach c_first before c_second so c_first has the smaller ExperimentConcept.id
    ExperimentConcept.objects.create(experiment=exp_hash, concept=c_first)
    ExperimentConcept.objects.create(experiment=exp_hash, concept=c_second)
    ExperimentConcept.objects.create(experiment=exp_db, concept=c_other)

    author = _make_user("author")
    post_with_t = PostModel.objects.create(
        user=author,
        category="question",
        title="해시 질문",
        body="본문",
        simulator_state={"type": "hash_table", "config": {"size": 8}},
    )
    post_no_t = PostModel.objects.create(
        user=author,
        category="free",
        title="자유 글",
        body="본문",
        simulator_state=None,
    )
    post_deleted = PostModel.objects.create(
        user=author,
        category="free",
        title="삭제된 글",
        body="본문",
        deleted_at=timezone.now(),
    )

    # Deleted post -> 404, missing post -> 404
    assert (
        APIClient().get(f"/api/v1/recommendations?context=post&post={post_deleted.id}").status_code
        == 404
    )
    assert APIClient().get("/api/v1/recommendations?context=post&post=999999").status_code == 404

    # Cold-start with T non-empty: hash-exp stays in candidates, post signal wins
    res_cold_t = APIClient().get(f"/api/v1/recommendations?context=post&post={post_with_t.id}")
    assert res_cold_t.status_code == 200
    recs_cold = res_cold_t.json()["data"]["recommendations"]
    assert recs_cold[0]["experiment"]["slug"] == "hash-exp"
    assert recs_cold[0]["reason"] == "이 글에서 다룬 해시 테이블을 직접 실험해 봐요"
    log_cold = RecommendationLog.objects.get(pk=recs_cold[0]["log_id"])
    assert set(log_cold.signals["cold_start"].keys()) == {"post", "intro", "popular"}
    assert log_cold.source_experiment_id is None

    # Personalized user with T non-empty
    learner = _make_user("postlearn")
    done_exp = Experiment.objects.create(
        slug="done-os",
        building=b["os"],
        type=t[ExperimentTypeKey.CPU_SCHEDULER],
        title="완료 OS",
        status=ExperimentStatus.PUBLISHED,
    )
    ExperimentProgress.objects.create(
        user=learner,
        experiment=done_exp,
        status=ProgressStatus.COMPLETED,
        last_visited_at=timezone.now(),
    )
    res_pers_t = _auth_client(learner).get(
        f"/api/v1/recommendations?context=post&post={post_with_t.id}"
    )
    assert res_pers_t.status_code == 200
    recs_pers = res_pers_t.json()["data"]["recommendations"]
    assert recs_pers[0]["experiment"]["slug"] == "hash-exp"
    assert recs_pers[0]["reason"] == "이 글에서 다룬 해시 테이블을 직접 실험해 봐요"
    log_pers = RecommendationLog.objects.get(pk=recs_pers[0]["log_id"])
    assert set(log_pers.signals.keys()) == {"prereq", "post", "cf", "follow"}
    assert log_pers.signals["post"] == 1.0
    assert log_pers.source_experiment_id is None

    # T empty (simulator_state=None): behaves identically to context=home
    res_pers_no_t = _auth_client(learner).get(
        f"/api/v1/recommendations?context=post&post={post_no_t.id}"
    )
    assert res_pers_no_t.status_code == 200
    recs_no_t = res_pers_no_t.json()["data"]["recommendations"]
    log_no_t = RecommendationLog.objects.get(pk=recs_no_t[0]["log_id"])
    assert set(log_no_t.signals.keys()) == {"prereq", "misconception", "cf", "follow"}
    assert log_no_t.source_experiment_id is None

    res_cold_no_t = APIClient().get(f"/api/v1/recommendations?context=post&post={post_no_t.id}")
    assert res_cold_no_t.status_code == 200
    log_cold_no_t = RecommendationLog.objects.get(
        pk=res_cold_no_t.json()["data"]["recommendations"][0]["log_id"]
    )
    assert set(log_cold_no_t.signals["cold_start"].keys()) == {"intro", "popular", "interest"}


@pytest.mark.django_db
def test_get_recommendations_fixed_query_count(
    django_assert_max_num_queries: Any,
) -> None:
    seeded = _seed_campus()
    b = seeded["buildings"]
    t = seeded["types"]

    concepts = [Concept.objects.create(slug=f"qc-{i}", name=f"개념{i}") for i in range(12)]
    for i in range(1, 12):
        ConceptPrerequisite.objects.create(concept=concepts[i], prerequisite=concepts[i - 1])

    exps = []
    for i in range(12):
        b_key = ["os", "network", "db", "ds"][i % 4]
        exp = Experiment.objects.create(
            slug=f"qexp-{i}",
            building=b[b_key],
            type=t[ExperimentTypeKey.CPU_SCHEDULER],
            title=f"쿼리 실험 {i}",
            difficulty=(i % 3) + 1,
            status=ExperimentStatus.PUBLISHED,
        )
        ExperimentConcept.objects.create(experiment=exp, concept=concepts[i])
        exps.append(exp)

    q = Question.objects.create(
        experiment=exps[2],
        key="q1",
        kind=QuestionKind.OX,
        body="질문",
        answer=True,
    )
    QuestionConcept.objects.create(question=q, concept=concepts[2])

    user = _make_user("qcount")
    InterestProfile.objects.create(
        user=user,
        preferred_buildings=["os"],
        goal=InterestGoal.INTERVIEW,
        level=InterestLevel.INTERMEDIATE,
        weights={"building_boost": {"os": 1.2}},
    )
    now = timezone.now()
    ExperimentProgress.objects.create(
        user=user,
        experiment=exps[0],
        status=ProgressStatus.COMPLETED,
        last_visited_at=now,
    )
    QuizAttempt.objects.create(
        user=user,
        question=q,
        context=AttemptContext.EXPERIMENT,
        answer=False,
        is_correct=False,
    )
    for target in exps[1:6]:
        ItemSimilarity.objects.create(
            source_experiment=exps[0],
            target_experiment=target,
            score=0.5,
            computed_at=now,
        )

    client = _auth_client(user)
    # Measured: 10 queries for personalized (auth), 5 queries for anonymous cold start.
    # Upper bounds fixed at measured + 2 (12 and 7) regardless of candidate count.
    with django_assert_max_num_queries(12):
        res = client.get("/api/v1/recommendations?context=home&limit=6")
    assert res.status_code == 200
    assert len(res.json()["data"]["recommendations"]) == 6

    with django_assert_max_num_queries(7):
        res_anon = APIClient().get("/api/v1/recommendations?context=home&limit=6")
    assert res_anon.status_code == 200
    assert len(res_anon.json()["data"]["recommendations"]) == 6


@pytest.mark.django_db
def test_get_recommendations_attempts_only_without_completed_is_personalized() -> None:
    seeded = _seed_campus()
    b = seeded["buildings"]
    t = seeded["types"]

    c_pre = Concept.objects.create(slug="unmet-prereq", name="선행 개념")
    c_weak = Concept.objects.create(slug="deadlock-concept", name="교착 상태")
    c_other = Concept.objects.create(slug="other-concept", name="기타 개념")
    ConceptPrerequisite.objects.create(concept=c_weak, prerequisite=c_pre)
    ConceptPrerequisite.objects.create(concept=c_other, prerequisite=c_pre)

    exp_weak = Experiment.objects.create(
        slug="deadlock-exp",
        building=b["os"],
        type=t[ExperimentTypeKey.CPU_SCHEDULER],
        title="교착 상태 실험",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    exp_other = Experiment.objects.create(
        slug="other-exp",
        building=b["network"],
        type=t[ExperimentTypeKey.URL_JOURNEY],
        title="네트워크 실험",
        difficulty=1,
        status=ExperimentStatus.PUBLISHED,
    )
    ExperimentConcept.objects.create(experiment=exp_weak, concept=c_weak)
    ExperimentConcept.objects.create(experiment=exp_other, concept=c_other)

    q_weak = Question.objects.create(
        experiment=exp_weak,
        key="q-deadlock",
        kind=QuestionKind.OX,
        body="교착 상태 조건?",
        answer=True,
    )
    QuestionConcept.objects.create(question=q_weak, concept=c_weak)

    # completed 0건, 최근 14일 이내 오답 1건 -> 콜드 스타트가 아니라 개인화 경로
    user = _make_user("attemptonly")
    QuizAttempt.objects.create(
        user=user,
        question=q_weak,
        context=AttemptContext.EXPERIMENT,
        answer=False,
        is_correct=False,
    )

    res = _auth_client(user).get("/api/v1/recommendations?context=home&limit=2")
    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    assert recs[0]["experiment"]["slug"] == "deadlock-exp"
    assert recs[0]["reason"] == "지난 퀴즈에서 틀린 교착 상태를 다시 다뤄요"

    log = RecommendationLog.objects.get(pk=recs[0]["log_id"])
    assert set(log.signals.keys()) == {"prereq", "misconception", "cf", "follow"}
    assert "cold_start" not in log.signals
    assert log.signals["misconception"] == 1.0


@pytest.mark.django_db
def test_head_recommendations_returns_405_and_creates_no_logs() -> None:
    seeded = _seed_campus()
    Experiment.objects.create(
        slug="head-exp",
        building=seeded["buildings"]["os"],
        type=seeded["types"][ExperimentTypeKey.CPU_SCHEDULER],
        title="HEAD 테스트 실험",
        status=ExperimentStatus.PUBLISHED,
    )

    res = APIClient().head("/api/v1/recommendations?context=home")
    assert res.status_code == 405
    assert RecommendationLog.objects.count() == 0

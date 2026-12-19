from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest import mock

import pytest
from django.apps import apps as django_apps
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.services import issue_access_token
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.conference.models import Follow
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
from apps.recommendations import services as recommendation_services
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
    ]:
        t, _ = ExperimentType.objects.get_or_create(key=key, defaults={"name": name})
        types[key] = t
    return {
        "buildings": {"os": os_bldg, "network": net_bldg, "db": db_bldg, "ds": ds_bldg},
        "types": types,
    }


def _make_user(prefix: str, *, is_active: bool = True, deleted_at: Any = None) -> User:
    suffix = secrets.token_hex(4)
    user = User.objects.create_user(
        email=f"{prefix}-{suffix}@example.com",
        password=secrets.token_urlsafe(12),
        nickname=f"{prefix[:6]}{suffix[:4]}",
    )
    if not is_active or deleted_at is not None:
        user.is_active = is_active
        user.deleted_at = deleted_at
        user.save(update_fields=["is_active", "deleted_at"])
    return user


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    token, _ = issue_access_token(user)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def _make_personalized_learner(
    seeded: dict[str, Any],
    *,
    prefix: str = "me",
) -> tuple[User, Experiment, Concept]:
    """완료 실험 1건을 가진 개인화 대상 사용자와 기준 선행 개념을 생성한다."""
    c_unmet = Concept.objects.create(slug=f"unmet-{secrets.token_hex(3)}", name="미충족 선행")
    exp_done = Experiment.objects.create(
        slug=f"done-{secrets.token_hex(3)}",
        building=seeded["buildings"]["os"],
        type=seeded["types"][ExperimentTypeKey.CPU_SCHEDULER],
        title="완료한 실험",
        difficulty=1,
        status=ExperimentStatus.PUBLISHED,
    )
    user = _make_user(prefix)
    ExperimentProgress.objects.create(
        user=user,
        experiment=exp_done,
        status=ProgressStatus.COMPLETED,
        last_visited_at=timezone.now() - timedelta(hours=1),
    )
    return user, exp_done, c_unmet


def _make_gated_experiment(
    seeded: dict[str, Any],
    *,
    slug: str,
    building_key: str,
    type_key: ExperimentTypeKey,
    unmet_prereq: Concept,
    concept_name: str,
) -> Experiment:
    """prereq=0이 되도록 미충족 선행 개념을 연결한 공개 실험을 생성한다."""
    concept = Concept.objects.create(slug=f"c-{slug}", name=concept_name)
    ConceptPrerequisite.objects.create(concept=concept, prerequisite=unmet_prereq)
    exp = Experiment.objects.create(
        slug=slug,
        building=seeded["buildings"][building_key],
        type=seeded["types"][type_key],
        title=f"실험 {slug}",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    ExperimentConcept.objects.create(experiment=exp, concept=concept)
    return exp


@pytest.mark.django_db
def test_follow_signal_zero_followings_records_zero() -> None:
    seeded = _seed_campus()
    me, _, c_unmet = _make_personalized_learner(seeded, prefix="nofol")
    exp = _make_gated_experiment(
        seeded,
        slug="f-zero-exp",
        building_key="network",
        type_key=ExperimentTypeKey.URL_JOURNEY,
        unmet_prereq=c_unmet,
        concept_name="HTTP",
    )

    res = _auth_client(me).get("/api/v1/recommendations?context=home&limit=3")
    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    assert [r["experiment"]["slug"] for r in recs] == [exp.slug]
    log = RecommendationLog.objects.get(pk=recs[0]["log_id"])
    assert log.signals["follow"] == 0.0


@pytest.mark.django_db
def test_follow_signal_counts_1_3_5_and_reason_n_value() -> None:
    seeded = _seed_campus()
    me, _, c_unmet = _make_personalized_learner(seeded, prefix="cnt")

    exp_1 = _make_gated_experiment(
        seeded,
        slug="f-one",
        building_key="network",
        type_key=ExperimentTypeKey.URL_JOURNEY,
        unmet_prereq=c_unmet,
        concept_name="DNS",
    )
    exp_3 = _make_gated_experiment(
        seeded,
        slug="f-three",
        building_key="db",
        type_key=ExperimentTypeKey.DB_INDEX,
        unmet_prereq=c_unmet,
        concept_name="인덱스",
    )
    exp_5 = _make_gated_experiment(
        seeded,
        slug="f-five",
        building_key="ds",
        type_key=ExperimentTypeKey.HASH_TABLE,
        unmet_prereq=c_unmet,
        concept_name="해시 테이블",
    )

    now = timezone.now()
    peers = [_make_user(f"peer{i}") for i in range(5)]
    for peer in peers:
        Follow.objects.create(follower=me, following=peer)

    # 1명 완료 -> follow = 1/3
    ExperimentProgress.objects.create(
        user=peers[0],
        experiment=exp_1,
        status=ProgressStatus.COMPLETED,
        last_visited_at=now - timedelta(days=1),
    )
    # 3명 완료 -> follow = 1.0
    for peer in peers[:3]:
        ExperimentProgress.objects.create(
            user=peer,
            experiment=exp_3,
            status=ProgressStatus.COMPLETED,
            last_visited_at=now - timedelta(days=2),
        )
    # 5명 완료 -> follow = 1.0, 문구에는 실제 인원 5명 표시
    for peer in peers:
        ExperimentProgress.objects.create(
            user=peer,
            experiment=exp_5,
            status=ProgressStatus.COMPLETED,
            last_visited_at=now - timedelta(days=3),
        )

    res = _auth_client(me).get("/api/v1/recommendations?context=home&limit=5")
    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    by_slug = {r["experiment"]["slug"]: r for r in recs}
    logs_by_slug = {
        slug: RecommendationLog.objects.get(pk=item["log_id"]) for slug, item in by_slug.items()
    }

    assert logs_by_slug["f-one"].signals["follow"] == pytest.approx(round(1 / 3, 4))
    assert logs_by_slug["f-three"].signals["follow"] == 1.0
    assert logs_by_slug["f-five"].signals["follow"] == 1.0

    assert by_slug["f-one"]["reason"] == "팔로우한 연구원 1명이 한 실험이에요"
    assert by_slug["f-three"]["reason"] == "팔로우한 연구원 3명이 한 실험이에요"
    assert by_slug["f-five"]["reason"] == "팔로우한 연구원 5명이 한 실험이에요"


@pytest.mark.django_db
def test_follow_signal_30d_boundary_null_visited_and_non_completed_excluded() -> None:
    seeded = _seed_campus()
    me, _, c_unmet = _make_personalized_learner(seeded, prefix="win")

    exp_in = _make_gated_experiment(
        seeded,
        slug="f-in-30d",
        building_key="network",
        type_key=ExperimentTypeKey.URL_JOURNEY,
        unmet_prereq=c_unmet,
        concept_name="최근 완료",
    )
    exp_out = _make_gated_experiment(
        seeded,
        slug="f-out-30d",
        building_key="db",
        type_key=ExperimentTypeKey.DB_INDEX,
        unmet_prereq=c_unmet,
        concept_name="오래된 완료",
    )
    exp_null = _make_gated_experiment(
        seeded,
        slug="f-null-visit",
        building_key="ds",
        type_key=ExperimentTypeKey.HASH_TABLE,
        unmet_prereq=c_unmet,
        concept_name="시각 없음",
    )
    exp_inprog = _make_gated_experiment(
        seeded,
        slug="f-in-progress",
        building_key="os",
        type_key=ExperimentTypeKey.CPU_SCHEDULER,
        unmet_prereq=c_unmet,
        concept_name="진행 중",
    )

    now = timezone.now()
    peer = _make_user("peerw")
    Follow.objects.create(follower=me, following=peer)

    # 30일 경계 안 (+1분): 집계 포함
    ExperimentProgress.objects.create(
        user=peer,
        experiment=exp_in,
        status=ProgressStatus.COMPLETED,
        last_visited_at=now - timedelta(days=30) + timedelta(minutes=1),
    )
    # 30일 경계 밖 (-1분): 제외 (31일로 변이되면 실패)
    ExperimentProgress.objects.create(
        user=peer,
        experiment=exp_out,
        status=ProgressStatus.COMPLETED,
        last_visited_at=now - timedelta(days=30) - timedelta(minutes=1),
    )
    # last_visited_at NULL: 제외
    ExperimentProgress.objects.create(
        user=peer,
        experiment=exp_null,
        status=ProgressStatus.COMPLETED,
        last_visited_at=None,
    )
    # in_progress (completed 아님): 제외
    ExperimentProgress.objects.create(
        user=peer,
        experiment=exp_inprog,
        status=ProgressStatus.IN_PROGRESS,
        last_visited_at=now - timedelta(hours=1),
    )

    res = _auth_client(me).get("/api/v1/recommendations?context=home&limit=6")
    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    logs = {r["experiment"]["slug"]: RecommendationLog.objects.get(pk=r["log_id"]) for r in recs}

    assert recs[0]["experiment"]["slug"] == "f-in-30d"
    assert logs["f-in-30d"].signals["follow"] == pytest.approx(round(1 / 3, 4))
    assert logs["f-out-30d"].signals["follow"] == 0.0
    assert logs["f-null-visit"].signals["follow"] == 0.0
    assert logs["f-in-progress"].signals["follow"] == 0.0


@pytest.mark.django_db
def test_follow_signal_excludes_inactive_and_deleted_followings() -> None:
    seeded = _seed_campus()
    me, _, c_unmet = _make_personalized_learner(seeded, prefix="act")
    exp = _make_gated_experiment(
        seeded,
        slug="f-active-check",
        building_key="network",
        type_key=ExperimentTypeKey.URL_JOURNEY,
        unmet_prereq=c_unmet,
        concept_name="활성 검증",
    )

    now = timezone.now()
    active_peer = _make_user("actp", is_active=True, deleted_at=None)
    inactive_peer = _make_user("inact", is_active=False, deleted_at=None)
    deleted_peer = _make_user("delp", is_active=True, deleted_at=now - timedelta(hours=2))

    for peer in (active_peer, inactive_peer, deleted_peer):
        Follow.objects.create(follower=me, following=peer)
        ExperimentProgress.objects.create(
            user=peer,
            experiment=exp,
            status=ProgressStatus.COMPLETED,
            last_visited_at=now - timedelta(hours=1),
        )

    res = _auth_client(me).get("/api/v1/recommendations?context=home&limit=3")
    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    log = RecommendationLog.objects.get(pk=recs[0]["log_id"])

    # 활성 1명만 집계 -> 1/3 (탈퇴/비활성 필터 제거 시 1.0이 되어 실패)
    assert log.signals["follow"] == pytest.approx(round(1 / 3, 4))
    assert recs[0]["reason"] == "팔로우한 연구원 1명이 한 실험이에요"


@pytest.mark.django_db
def test_follow_signal_direction_ignores_followers_and_other_users_followings() -> None:
    seeded = _seed_campus()
    me, _, c_unmet = _make_personalized_learner(seeded, prefix="dir")
    exp_mine = _make_gated_experiment(
        seeded,
        slug="f-dir-mine",
        building_key="network",
        type_key=ExperimentTypeKey.URL_JOURNEY,
        unmet_prereq=c_unmet,
        concept_name="내 팔로잉",
    )
    exp_reverse = _make_gated_experiment(
        seeded,
        slug="f-dir-rev",
        building_key="db",
        type_key=ExperimentTypeKey.DB_INDEX,
        unmet_prereq=c_unmet,
        concept_name="나를 팔로우",
    )
    exp_third = _make_gated_experiment(
        seeded,
        slug="f-dir-other",
        building_key="ds",
        type_key=ExperimentTypeKey.HASH_TABLE,
        unmet_prereq=c_unmet,
        concept_name="남의 팔로잉",
    )

    now = timezone.now()
    my_following = _make_user("myfol")
    my_follower = _make_user("myfwr")
    stranger_a = _make_user("stra")
    stranger_b = _make_user("strb")

    # 내가 팔로우하는 대상
    Follow.objects.create(follower=me, following=my_following)
    # 나를 팔로우하는 대상 (반대 방향)
    Follow.objects.create(follower=my_follower, following=me)
    # 남이 팔로우하는 대상
    Follow.objects.create(follower=stranger_a, following=stranger_b)

    ExperimentProgress.objects.create(
        user=my_following,
        experiment=exp_mine,
        status=ProgressStatus.COMPLETED,
        last_visited_at=now - timedelta(hours=1),
    )
    ExperimentProgress.objects.create(
        user=my_follower,
        experiment=exp_reverse,
        status=ProgressStatus.COMPLETED,
        last_visited_at=now - timedelta(hours=1),
    )
    ExperimentProgress.objects.create(
        user=stranger_b,
        experiment=exp_third,
        status=ProgressStatus.COMPLETED,
        last_visited_at=now - timedelta(hours=1),
    )

    res = _auth_client(me).get("/api/v1/recommendations?context=home&limit=5")
    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    logs = {r["experiment"]["slug"]: RecommendationLog.objects.get(pk=r["log_id"]) for r in recs}

    assert recs[0]["experiment"]["slug"] == "f-dir-mine"
    assert logs["f-dir-mine"].signals["follow"] == pytest.approx(round(1 / 3, 4))
    assert logs["f-dir-rev"].signals["follow"] == 0.0
    assert logs["f-dir-other"].signals["follow"] == 0.0


@pytest.mark.django_db
def test_follow_signal_stronger_signal_wins_reason_and_cold_start_unchanged() -> None:
    seeded = _seed_campus()
    me, exp_done, c_unmet = _make_personalized_learner(seeded, prefix="prio")
    exp = _make_gated_experiment(
        seeded,
        slug="f-cf-beats-follow",
        building_key="db",
        type_key=ExperimentTypeKey.DB_INDEX,
        unmet_prereq=c_unmet,
        concept_name="CF 우세",
    )

    now = timezone.now()
    for i in range(3):
        peer = _make_user(f"pf{i}")
        Follow.objects.create(follower=me, following=peer)
        ExperimentProgress.objects.create(
            user=peer,
            experiment=exp,
            status=ProgressStatus.COMPLETED,
            last_visited_at=now - timedelta(hours=1),
        )
    # cf=0.9 (0.20*0.9=0.18) > follow=1.0 (0.15*1.0=0.15)
    ItemSimilarity.objects.create(
        source_experiment=exp_done,
        target_experiment=exp,
        score=0.9,
        computed_at=now,
    )

    res = _auth_client(me).get(
        f"/api/v1/recommendations?context=result&experiment={exp_done.slug}&limit=3"
    )
    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    assert recs[0]["experiment"]["slug"] == exp.slug
    assert recs[0]["reason"] == "비슷한 연구원들이 다음에 한 실험이에요"
    log = RecommendationLog.objects.get(pk=recs[0]["log_id"])
    assert log.signals["follow"] == 1.0
    assert log.signals["cf"] == 0.9

    # context=post(T 있음)에서도 follow 신호 계산·로그 기록
    PostModel = django_apps.get_model("lounge", "Post")
    post = PostModel.objects.create(
        user=me,
        category="question",
        title="인덱스 질문",
        body="본문",
        simulator_state={"type": "db_index", "config": {}},
    )
    res_post = _auth_client(me).get(f"/api/v1/recommendations?context=post&post={post.id}&limit=3")
    assert res_post.status_code == 200
    post_log = RecommendationLog.objects.get(
        pk=res_post.json()["data"]["recommendations"][0]["log_id"]
    )
    assert set(post_log.signals.keys()) == {"prereq", "post", "cf", "follow"}
    assert post_log.signals["follow"] == 1.0

    # 팔로우만 있고 풀이·completed가 없는 사용자는 여전히 콜드 스타트
    newbie = _make_user("fnew")
    active_peer = _make_user("fnewp")
    Follow.objects.create(follower=newbie, following=active_peer)
    ExperimentProgress.objects.create(
        user=active_peer,
        experiment=exp,
        status=ProgressStatus.COMPLETED,
        last_visited_at=now - timedelta(hours=1),
    )
    res_cold = _auth_client(newbie).get("/api/v1/recommendations?context=home&limit=3")
    assert res_cold.status_code == 200
    cold_log = RecommendationLog.objects.get(
        pk=res_cold.json()["data"]["recommendations"][0]["log_id"]
    )
    assert "cold_start" in cold_log.signals
    assert "follow" not in cold_log.signals


@pytest.mark.django_db
def test_follow_signal_fixed_query_count_with_multiple_followings(
    django_assert_max_num_queries: Any,
) -> None:
    seeded = _seed_campus()
    b = seeded["buildings"]
    t = seeded["types"]

    concepts = [Concept.objects.create(slug=f"fqc-{i}", name=f"개념{i}") for i in range(12)]
    for i in range(1, 12):
        ConceptPrerequisite.objects.create(concept=concepts[i], prerequisite=concepts[i - 1])

    exps = []
    for i in range(12):
        b_key = ["os", "network", "db", "ds"][i % 4]
        exp = Experiment.objects.create(
            slug=f"fqexp-{i}",
            building=b[b_key],
            type=t[ExperimentTypeKey.CPU_SCHEDULER],
            title=f"팔로우 쿼리 실험 {i}",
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

    me = _make_user("fqme")
    InterestProfile.objects.create(
        user=me,
        preferred_buildings=["os"],
        goal=InterestGoal.INTERVIEW,
        level=InterestLevel.INTERMEDIATE,
        weights={"building_boost": {"os": 1.2}},
    )
    now = timezone.now()
    ExperimentProgress.objects.create(
        user=me,
        experiment=exps[0],
        status=ProgressStatus.COMPLETED,
        last_visited_at=now,
    )
    QuizAttempt.objects.create(
        user=me,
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
    # 5명의 활성 팔로잉이 여러 실험 완료
    for p_idx in range(5):
        peer = _make_user(f"fqp{p_idx}")
        Follow.objects.create(follower=me, following=peer)
        for target in exps[1:8]:
            ExperimentProgress.objects.create(
                user=peer,
                experiment=target,
                status=ProgressStatus.COMPLETED,
                last_visited_at=now - timedelta(days=1),
            )

    client = _auth_client(me)
    # 기존 10회 + 팔로우 집계 1회 = 실측 11회 (기존 상한 12회 이내 유지)
    with django_assert_max_num_queries(12):
        res = client.get("/api/v1/recommendations?context=home&limit=6")
    assert res.status_code == 200
    assert len(res.json()["data"]["recommendations"]) == 6


@pytest.mark.django_db
def test_follow_signal_cold_start_score_and_order_unchanged() -> None:
    seeded = _seed_campus()
    c_unmet = Concept.objects.create(slug="cs-unmet", name="선행")
    exp_followed = _make_gated_experiment(
        seeded,
        slug="z-cs-followed",
        building_key="network",
        type_key=ExperimentTypeKey.URL_JOURNEY,
        unmet_prereq=c_unmet,
        concept_name="팔로우 완료 후보",
    )
    exp_plain = _make_gated_experiment(
        seeded,
        slug="a-cs-plain",
        building_key="db",
        type_key=ExperimentTypeKey.DB_INDEX,
        unmet_prereq=c_unmet,
        concept_name="일반 후보",
    )

    now = timezone.now()
    newbie_with_follows = _make_user("cswith")
    newbie_no_follows = _make_user("csnone")

    for i in range(3):
        peer = _make_user(f"csp{i}")
        Follow.objects.create(follower=newbie_with_follows, following=peer)
        ExperimentProgress.objects.create(
            user=peer,
            experiment=exp_followed,
            status=ProgressStatus.COMPLETED,
            last_visited_at=now - timedelta(hours=1),
        )

    res_with = _auth_client(newbie_with_follows).get("/api/v1/recommendations?context=home&limit=5")
    res_none = _auth_client(newbie_no_follows).get("/api/v1/recommendations?context=home&limit=5")
    assert res_with.status_code == 200
    assert res_none.status_code == 200

    recs_with = res_with.json()["data"]["recommendations"]
    recs_none = res_none.json()["data"]["recommendations"]
    slugs_with = [r["experiment"]["slug"] for r in recs_with]
    slugs_none = [r["experiment"]["slug"] for r in recs_none]
    assert slugs_with == slugs_none == [exp_followed.slug, exp_plain.slug]

    scores_with = {
        r["experiment"]["slug"]: RecommendationLog.objects.get(pk=r["log_id"]).score
        for r in recs_with
    }
    scores_none = {
        r["experiment"]["slug"]: RecommendationLog.objects.get(pk=r["log_id"]).score
        for r in recs_none
    }
    for slug in slugs_with:
        assert scores_with[slug] == pytest.approx(scores_none[slug])


@pytest.mark.django_db
def test_follow_signal_post_mode_contributes_to_score_and_order() -> None:
    seeded = _seed_campus()
    me, _, c_unmet = _make_personalized_learner(seeded, prefix="postsc")
    # 두 후보 모두 type=db_index(post=1.0), 서로 다른 연구동(다양성 감쇠 없음),
    # 알파벳상 a-post-plain < z-post-followed이지만 follow 기여(0.15)로 z-post-followed가 1위
    exp_followed = _make_gated_experiment(
        seeded,
        slug="z-post-followed",
        building_key="db",
        type_key=ExperimentTypeKey.DB_INDEX,
        unmet_prereq=c_unmet,
        concept_name="B+트리",
    )
    exp_plain = _make_gated_experiment(
        seeded,
        slug="a-post-plain",
        building_key="ds",
        type_key=ExperimentTypeKey.DB_INDEX,
        unmet_prereq=c_unmet,
        concept_name="복합 인덱스",
    )

    now = timezone.now()
    for i in range(3):
        peer = _make_user(f"pstp{i}")
        Follow.objects.create(follower=me, following=peer)
        ExperimentProgress.objects.create(
            user=peer,
            experiment=exp_followed,
            status=ProgressStatus.COMPLETED,
            last_visited_at=now - timedelta(hours=1),
        )

    PostModel = django_apps.get_model("lounge", "Post")
    post = PostModel.objects.create(
        user=me,
        category="question",
        title="인덱스 질문",
        body="본문",
        simulator_state={"type": "db_index", "config": {}},
    )

    res = _auth_client(me).get(f"/api/v1/recommendations?context=post&post={post.id}&limit=5")
    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    assert [r["experiment"]["slug"] for r in recs] == [exp_followed.slug, exp_plain.slug]

    log_followed = RecommendationLog.objects.get(pk=recs[0]["log_id"])
    log_plain = RecommendationLog.objects.get(pk=recs[1]["log_id"])
    assert log_followed.signals == {"prereq": 0.0, "post": 1.0, "cf": 0.0, "follow": 1.0}
    assert log_followed.score == pytest.approx(0.30 * 1.0 + 0.15 * 1.0)
    assert log_plain.score == pytest.approx(0.30 * 1.0)


@pytest.mark.django_db
def test_follow_signal_exact_30d_boundary_inclusive() -> None:
    seeded = _seed_campus()
    me, _, c_unmet = _make_personalized_learner(seeded, prefix="exact")
    exp = _make_gated_experiment(
        seeded,
        slug="f-exact-30d",
        building_key="network",
        type_key=ExperimentTypeKey.URL_JOURNEY,
        unmet_prereq=c_unmet,
        concept_name="정각 경계",
    )

    fixed = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)
    peer = _make_user("expeer")
    Follow.objects.create(follower=me, following=peer)
    ExperimentProgress.objects.create(
        user=peer,
        experiment=exp,
        status=ProgressStatus.COMPLETED,
        last_visited_at=fixed - timedelta(days=30),
    )

    with mock.patch.object(recommendation_services.timezone, "now", return_value=fixed):
        res = _auth_client(me).get("/api/v1/recommendations?context=home&limit=3")

    assert res.status_code == 200
    recs = res.json()["data"]["recommendations"]
    assert recs[0]["experiment"]["slug"] == exp.slug
    log = RecommendationLog.objects.get(pk=recs[0]["log_id"])
    assert log.signals["follow"] == pytest.approx(round(1 / 3, 4))
    assert recs[0]["reason"] == "팔로우한 연구원 1명이 한 실험이에요"

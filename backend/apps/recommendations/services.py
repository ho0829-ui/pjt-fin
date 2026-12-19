from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from django.apps import apps
from django.db import transaction
from django.db.models import Count, F, Max
from django.utils import timezone

from apps.common.exceptions import NotFound
from apps.conference.models import Follow
from apps.labs.models import ConceptPrerequisite, Experiment, ExperimentConcept, ExperimentStatus
from apps.quizzes.models import (
    AttemptContext,
    ExperimentProgress,
    ProgressStatus,
    QuestionConcept,
    QuizAttempt,
)
from apps.recommendations.engine import (
    CandidateExperiment,
    ConceptRef,
    ScoredCandidate,
    UserInterest,
    build_reason,
    compute_similarities,
    filter_candidates,
    score_cold_start,
    score_personalized,
    select_with_diversity,
)
from apps.recommendations.models import (
    InterestProfile,
    ItemSimilarity,
    RecommendationContext,
    RecommendationLog,
)

POPULARITY_WINDOW_DAYS = 30
FOLLOW_ACTIVITY_WINDOW_DAYS = 30
WEAK_ATTEMPT_WINDOW_DAYS = 14
CF_RECENT_COMPLETED_LIMIT = 5


def _load_published_candidates() -> tuple[
    list[CandidateExperiment],
    dict[str, CandidateExperiment],
    dict[str, set[int]],
]:
    """공개 실험 + 개념 + 선행 개념을 고정 3회 쿼리로 적재한다."""
    experiments = list(
        Experiment.objects.filter(status=ExperimentStatus.PUBLISHED)
        .select_related("building")
        .only(
            "id",
            "slug",
            "title",
            "type_id",
            "difficulty",
            "is_flagship",
            "building__slug",
            "building__name",
        )
        .order_by("id")
    )
    if not experiments:
        return [], {}, {}

    exp_ids = [exp.id for exp in experiments]
    exp_concepts_map: dict[int, list[ConceptRef]] = defaultdict(list)
    all_concept_ids: set[int] = set()

    for link in (
        ExperimentConcept.objects.filter(experiment_id__in=exp_ids)
        .select_related("concept")
        .only("id", "experiment_id", "concept__id", "concept__slug", "concept__name")
        .order_by("id")
    ):
        ref = ConceptRef(
            id=link.concept.id,
            slug=link.concept.slug,
            name=link.concept.name,
        )
        exp_concepts_map[link.experiment_id].append(ref)
        all_concept_ids.add(link.concept.id)

    prereqs_by_concept: dict[int, list[ConceptRef]] = defaultdict(list)
    if all_concept_ids:
        for edge in (
            ConceptPrerequisite.objects.filter(concept_id__in=all_concept_ids)
            .select_related("prerequisite")
            .only(
                "concept_id",
                "prerequisite__id",
                "prerequisite__slug",
                "prerequisite__name",
            )
            .order_by("prerequisite__id", "prerequisite__slug")
        ):
            prereqs_by_concept[edge.concept_id].append(
                ConceptRef(
                    id=edge.prerequisite.id,
                    slug=edge.prerequisite.slug,
                    name=edge.prerequisite.name,
                )
            )

    candidates: list[CandidateExperiment] = []
    by_slug: dict[str, CandidateExperiment] = {}
    type_concepts: dict[str, set[int]] = defaultdict(set)

    for exp in experiments:
        concepts = tuple(exp_concepts_map.get(exp.id, ()))
        for concept in concepts:
            type_concepts[exp.type_id].add(concept.id)

        prereq_by_id: dict[int, ConceptRef] = {}
        for concept in concepts:
            for prereq in prereqs_by_concept.get(concept.id, ()):
                prereq_by_id.setdefault(prereq.id, prereq)
        prereqs = tuple(sorted(prereq_by_id.values(), key=lambda c: (c.id, c.slug)))

        cand = CandidateExperiment(
            id=exp.id,
            slug=exp.slug,
            title=exp.title,
            building_slug=exp.building.slug,
            building_name=exp.building.name,
            type_key=exp.type_id,
            difficulty=exp.difficulty,
            is_flagship=exp.is_flagship,
            concepts=concepts,
            prerequisites=prereqs,
        )
        candidates.append(cand)
        by_slug[cand.slug] = cand

    return candidates, by_slug, type_concepts


def _resolve_post_concepts(
    post_id: int,
    type_concepts: dict[str, set[int]],
) -> tuple[set[int] | None, bool]:
    """라운지 글 기준 개념 집합 T와 모델 미존재 여부(force_cold_start)를 반환한다."""
    try:
        post_model = apps.get_model("lounge", "Post")
    except LookupError:
        return None, True

    post = (
        post_model.objects.filter(pk=post_id, deleted_at__isnull=True)
        .only("id", "simulator_state")
        .first()
    )
    if post is None:
        raise NotFound(message="게시글을 찾을 수 없어요.")

    sim_state = post.simulator_state
    post_type = ""
    if isinstance(sim_state, dict):
        raw_type = sim_state.get("type")
        if isinstance(raw_type, str):
            post_type = raw_type.strip()

    if not post_type:
        return set(), False
    return set(type_concepts.get(post_type, set())), False


def _load_user_interest(user_id: int) -> UserInterest | None:
    profile = (
        InterestProfile.objects.filter(user_id=user_id)
        .only("preferred_buildings", "level", "weights")
        .first()
    )
    if profile is None:
        return None

    preferred = (
        frozenset(str(s) for s in profile.preferred_buildings)
        if isinstance(profile.preferred_buildings, list)
        else frozenset()
    )
    boost: dict[str, float] = {}
    if isinstance(profile.weights, dict):
        raw_boost = profile.weights.get("building_boost")
        if isinstance(raw_boost, dict):
            for slug, val in raw_boost.items():
                try:
                    boost[str(slug)] = float(val)
                except (TypeError, ValueError):
                    continue

    return UserInterest(
        preferred_buildings=preferred,
        building_boost=boost,
        level=profile.level,
    )


def _compute_quiz_question_sets(
    attempts: list[tuple[int, bool, datetime]],
    *,
    now: datetime,
) -> tuple[set[int], set[int]]:
    """사용자 풀이 목록에서 정답 문항 집합과 최근 14일 미해결 오답 문항 집합을 계산한다."""
    cutoff_14d = now - timedelta(days=WEAK_ATTEMPT_WINDOW_DAYS)
    correct_q_ids: set[int] = set()
    latest_correct_at: dict[int, datetime] = {}
    latest_recent_wrong_at: dict[int, datetime] = {}

    for q_id, is_correct, created_at in attempts:
        if is_correct:
            correct_q_ids.add(q_id)
            prev = latest_correct_at.get(q_id)
            if prev is None or created_at > prev:
                latest_correct_at[q_id] = created_at
        elif created_at >= cutoff_14d:
            prev_w = latest_recent_wrong_at.get(q_id)
            if prev_w is None or created_at > prev_w:
                latest_recent_wrong_at[q_id] = created_at

    weak_q_ids: set[int] = set()
    for q_id, wrong_at in latest_recent_wrong_at.items():
        corr_at = latest_correct_at.get(q_id)
        if corr_at is None or corr_at <= wrong_at:
            weak_q_ids.add(q_id)

    return correct_q_ids, weak_q_ids


def _load_popularity_counts(candidate_ids: list[int], *, now: datetime) -> dict[int, int]:
    if not candidate_ids:
        return {}
    cutoff_30d = now - timedelta(days=POPULARITY_WINDOW_DAYS)
    rows = (
        ExperimentProgress.objects.filter(
            experiment_id__in=candidate_ids,
            status=ProgressStatus.COMPLETED,
            last_visited_at__isnull=False,
            last_visited_at__gte=cutoff_30d,
        )
        .values("experiment_id")
        .annotate(cnt=Count("id"))
    )
    return {row["experiment_id"]: int(row["cnt"]) for row in rows}


def _load_follow_activity_counts(
    user_id: int,
    candidate_ids: list[int],
    *,
    now: datetime,
) -> dict[int, int]:
    """내가 팔로우한 활성 사용자가 최근 30일 내 완료한 후보별 서로 다른 사용자 수를 집계한다."""
    if not candidate_ids:
        return {}
    cutoff_30d = now - timedelta(days=FOLLOW_ACTIVITY_WINDOW_DAYS)
    following_ids = Follow.objects.filter(
        follower_id=user_id,
        following__is_active=True,
        following__deleted_at__isnull=True,
    ).values("following_id")
    rows = (
        ExperimentProgress.objects.filter(
            user_id__in=following_ids,
            experiment_id__in=candidate_ids,
            status=ProgressStatus.COMPLETED,
            last_visited_at__isnull=False,
            last_visited_at__gte=cutoff_30d,
        )
        .values("experiment_id")
        .annotate(cnt=Count("user_id", distinct=True))
    )
    return {int(row["experiment_id"]): int(row["cnt"]) for row in rows}


def get_recommendations(
    *,
    user: Any | None,
    context: str,
    experiment_slug: str | None = None,
    post_id: int | None = None,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """추천 목록을 계산하고 RecommendationLog를 bulk_create한 뒤 응답 항목을 반환한다."""
    now = timezone.now()
    all_published, by_slug, type_concepts = _load_published_candidates()

    source_experiment_id: int | None = None
    if context == RecommendationContext.RESULT:
        source_cand = by_slug.get(experiment_slug or "")
        if source_cand is None:
            raise NotFound(message="실험을 찾을 수 없어요.")
        source_experiment_id = source_cand.id

    post_concept_ids: set[int] | None = None
    force_cold_start = False
    if context == RecommendationContext.POST:
        assert post_id is not None
        post_concept_ids, force_cold_start = _resolve_post_concepts(post_id, type_concepts)

    is_logged_in = bool(user and user.is_authenticated)
    interest: UserInterest | None = None
    completed_ordered: list[int] = []
    completed_ids: set[int] = set()
    attempts: list[tuple[int, bool, datetime]] = []

    if is_logged_in:
        interest = _load_user_interest(user.id)
        completed_ordered = list(
            ExperimentProgress.objects.filter(
                user_id=user.id,
                status=ProgressStatus.COMPLETED,
            )
            .order_by(F("last_visited_at").desc(nulls_last=True), "-id")
            .values_list("experiment_id", flat=True)
        )
        completed_ids = set(completed_ordered)
        attempts = list(
            QuizAttempt.objects.filter(user_id=user.id).values_list(
                "question_id",
                "is_correct",
                "created_at",
            )
        )

    candidates = filter_candidates(
        all_published,
        completed_ids=completed_ids,
        excluded_experiment_id=source_experiment_id,
    )
    if not candidates:
        return []

    is_cold_start = force_cold_start or (not is_logged_in) or (not completed_ids and not attempts)
    mastered_concept_ids: set[int] = set()
    weak_concept_ids: set[int] = set()

    if is_cold_start:
        popularity = _load_popularity_counts([c.id for c in candidates], now=now)
        scored: list[ScoredCandidate] = score_cold_start(
            candidates,
            popularity_counts=popularity,
            interest=interest,
            post_concept_ids=post_concept_ids,
        )
    else:
        published_by_id = {c.id: c for c in all_published}
        unloaded_completed: set[int] = set()
        for exp_id in completed_ids:
            cand = published_by_id.get(exp_id)
            if cand is not None:
                mastered_concept_ids.update(c.id for c in cand.concepts)
            else:
                unloaded_completed.add(exp_id)
        if unloaded_completed:
            mastered_concept_ids.update(
                ExperimentConcept.objects.filter(
                    experiment_id__in=unloaded_completed,
                ).values_list("concept_id", flat=True)
            )

        correct_q_ids, weak_q_ids = _compute_quiz_question_sets(attempts, now=now)
        relevant_q_ids = correct_q_ids | weak_q_ids
        if relevant_q_ids:
            for q_id, concept_id in QuestionConcept.objects.filter(
                question_id__in=relevant_q_ids,
            ).values_list("question_id", "concept_id"):
                if q_id in correct_q_ids:
                    mastered_concept_ids.add(concept_id)
                if q_id in weak_q_ids:
                    weak_concept_ids.add(concept_id)

        candidate_ids = [c.id for c in candidates]
        source_set = (
            [source_experiment_id]
            if source_experiment_id is not None
            else completed_ordered[:CF_RECENT_COMPLETED_LIMIT]
        )
        cf_max_scores: dict[int, float] = {}
        if source_set:
            for row in (
                ItemSimilarity.objects.filter(
                    source_experiment_id__in=source_set,
                    target_experiment_id__in=candidate_ids,
                )
                .values("target_experiment_id")
                .annotate(max_score=Max("score"))
            ):
                cf_max_scores[int(row["target_experiment_id"])] = float(row["max_score"])

        follow_activity_counts = _load_follow_activity_counts(
            user.id,
            candidate_ids,
            now=now,
        )

        scored = score_personalized(
            candidates,
            mastered_concept_ids=mastered_concept_ids,
            weak_concept_ids=weak_concept_ids,
            cf_max_scores=cf_max_scores,
            follow_activity_counts=follow_activity_counts,
            interest=interest,
            user_id=user.id if is_logged_in else None,
            post_concept_ids=post_concept_ids,
        )

    selected = select_with_diversity(scored, limit=limit)
    if not selected:
        return []

    reasons = [
        build_reason(
            item,
            mastered_concept_ids=mastered_concept_ids,
            weak_concept_ids=weak_concept_ids,
            post_concept_ids=post_concept_ids,
        )
        for item in selected
    ]

    log_rows = [
        RecommendationLog(
            user=user if is_logged_in else None,
            experiment_id=item.candidate.id,
            context=context,
            source_experiment_id=source_experiment_id,
            rank=idx,
            score=item.score,
            reason=reason,
            signals=item.signals,
        )
        for idx, (item, reason) in enumerate(zip(selected, reasons, strict=True), start=1)
    ]
    created_logs = RecommendationLog.objects.bulk_create(log_rows)

    return [
        {
            "log_id": log.id,
            "rank": log.rank,
            "reason": log.reason,
            "experiment": {
                "slug": item.candidate.slug,
                "title": item.candidate.title,
                "building_slug": item.candidate.building_slug,
                "type_key": item.candidate.type_key,
                "difficulty": item.candidate.difficulty,
                "is_flagship": item.candidate.is_flagship,
            },
        }
        for log, item in zip(created_logs, selected, strict=True)
    ]


def record_recommendation_click(*, user: Any | None, log_id: int) -> dict[str, Any]:
    """추천 클릭 시각을 멱등적으로 기록한다. 남의 로그는 404로 존재를 숨긴다."""
    log = RecommendationLog.objects.filter(pk=log_id).only("id", "user_id", "clicked_at").first()
    if log is None:
        raise NotFound(message="추천 기록을 찾을 수 없어요.")

    if log.user_id is not None:
        is_logged_in = bool(user and user.is_authenticated)
        if not is_logged_in or user.id != log.user_id:
            raise NotFound(message="추천 기록을 찾을 수 없어요.")

    if log.clicked_at is not None:
        clicked_at = log.clicked_at
    else:
        now = timezone.now()
        updated = RecommendationLog.objects.filter(
            pk=log_id,
            clicked_at__isnull=True,
        ).update(clicked_at=now)
        if updated == 1:
            clicked_at = now
        else:
            clicked_at = RecommendationLog.objects.values_list(
                "clicked_at",
                flat=True,
            ).get(pk=log_id)

    return {
        "log_id": log.id,
        "clicked_at": clicked_at,
    }


RECOMPUTE_SIMILARITIES_TASK_NAME = "recommendations.recompute_similarities"


def recompute_similarities() -> dict[str, int]:
    """완료·실험 풀이 이진 행렬로 ItemSimilarity 상위 20개를 기준 실험 단위로 교체한다."""
    pairs: set[tuple[int, int]] = set(
        ExperimentProgress.objects.filter(status=ProgressStatus.COMPLETED).values_list(
            "user_id",
            "experiment_id",
        )
    )
    pairs.update(
        QuizAttempt.objects.filter(context=AttemptContext.EXPERIMENT)
        .values_list("user_id", "question__experiment_id")
        .distinct()
    )

    similarities = compute_similarities(pairs)
    now = timezone.now()

    existing_sources = set(
        ItemSimilarity.objects.values_list("source_experiment_id", flat=True).distinct()
    )
    stale_sources = existing_sources - set(similarities.keys())
    if stale_sources:
        with transaction.atomic():
            ItemSimilarity.objects.filter(source_experiment_id__in=stale_sources).delete()

    rows_written = 0
    for source_id, targets in similarities.items():
        with transaction.atomic():
            ItemSimilarity.objects.filter(source_experiment_id=source_id).delete()
            new_rows = [
                ItemSimilarity(
                    source_experiment_id=source_id,
                    target_experiment_id=target_id,
                    score=score,
                    computed_at=now,
                )
                for target_id, score in targets
            ]
            ItemSimilarity.objects.bulk_create(new_rows)
            rows_written += len(new_rows)

    return {
        "sources_updated": len(similarities),
        "sources_cleared": len(stale_sources),
        "rows_written": rows_written,
    }

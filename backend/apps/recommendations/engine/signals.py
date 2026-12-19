from __future__ import annotations

from collections.abc import Mapping, Set
from dataclasses import dataclass


@dataclass(frozen=True)
class ConceptRef:
    id: int
    slug: str
    name: str


@dataclass(frozen=True)
class CandidateExperiment:
    id: int
    slug: str
    title: str
    building_slug: str
    building_name: str
    type_key: str
    difficulty: int
    is_flagship: bool
    # ExperimentConcept.id 오름차순으로 정렬된 개념 목록(대표·매칭 개념 선택을 결정적으로 보장)
    concepts: tuple[ConceptRef, ...]
    # C(E)의 선행 개념 합집합 P(E), (id, slug) 오름차순
    prerequisites: tuple[ConceptRef, ...]


@dataclass(frozen=True)
class UserInterest:
    preferred_buildings: frozenset[str]
    building_boost: Mapping[str, float]
    level: str


def prereq_signal(candidate: CandidateExperiment, mastered_concept_ids: Set[int]) -> float:
    """P(E)가 비면 0.5(입문), 아니면 |P(E) ∩ M| / |P(E)|."""
    prereq_ids = {c.id for c in candidate.prerequisites}
    if not prereq_ids:
        return 0.5
    return len(prereq_ids & mastered_concept_ids) / len(prereq_ids)


def misconception_signal(candidate: CandidateExperiment, weak_concept_ids: Set[int]) -> float:
    """C(E)가 비면 0, 아니면 min(1, |C(E) ∩ W| / |C(E)|)."""
    concept_ids = {c.id for c in candidate.concepts}
    if not concept_ids:
        return 0.0
    return min(1.0, len(concept_ids & weak_concept_ids) / len(concept_ids))


def post_signal(candidate: CandidateExperiment, post_concept_ids: Set[int]) -> float:
    """context=post 전용: C(E) 또는 T가 비면 0, 아니면 |C(E) ∩ T| / |C(E)|."""
    concept_ids = {c.id for c in candidate.concepts}
    if not concept_ids or not post_concept_ids:
        return 0.0
    return len(concept_ids & post_concept_ids) / len(concept_ids)


def cf_signal(candidate_id: int, cf_max_scores: Mapping[int, float]) -> float:
    """기준 집합 S에서 후보 실험 E로의 ItemSimilarity 최댓값 (0~1)."""
    raw = float(cf_max_scores.get(candidate_id, 0.0))
    return max(0.0, min(1.0, raw))


FOLLOW_SATURATION_COUNT = 3


def follow_signal(
    candidate: CandidateExperiment,
    follow_activity_counts: Mapping[int, int] | None = None,
    *,
    user_id: int | None = None,
) -> float:
    """팔로잉 연구원의 최근 30일 완료 활동 신호: min(1, 활동 수 / 3)."""
    del user_id
    if not follow_activity_counts:
        return 0.0
    count = int(follow_activity_counts.get(candidate.id, 0))
    if count <= 0:
        return 0.0
    return min(1.0, count / FOLLOW_SATURATION_COUNT)

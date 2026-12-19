from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, replace
from typing import Any

from apps.recommendations.engine.signals import (
    CandidateExperiment,
    UserInterest,
    cf_signal,
    follow_signal,
    misconception_signal,
    post_signal,
    prereq_signal,
)

EXCLUDED_TYPE_KEYS = frozenset({"cache_toggle"})

SIGNAL_WEIGHTS: Mapping[str, float] = {
    "prereq": 0.35,
    "misconception": 0.30,
    "cf": 0.20,
    "follow": 0.15,
}
POST_SIGNAL_WEIGHT = 0.30
DIVERSITY_DECAY = 0.8

_DIFFICULTY_MULTIPLIERS: Mapping[str, Mapping[int, float]] = {
    "beginner": {1: 1.2, 2: 1.0, 3: 0.8},
    "intermediate": {1: 1.0, 2: 1.0, 3: 1.0},
    "advanced": {1: 0.8, 2: 1.0, 3: 1.2},
}


@dataclass(frozen=True)
class ScoredCandidate:
    candidate: CandidateExperiment
    score: float
    signals: dict[str, Any]
    contributions: dict[str, float]
    is_cold_start: bool = False
    is_post_mode: bool = False
    follow_count: int = 0


def filter_candidates(
    experiments: Sequence[CandidateExperiment],
    *,
    completed_ids: Set[int],
    excluded_experiment_id: int | None = None,
) -> list[CandidateExperiment]:
    """완료 실험·기준 실험(context=result)·관제실 시연(cache_toggle)을 후보에서 제외한다."""
    result: list[CandidateExperiment] = []
    for exp in experiments:
        if exp.type_key in EXCLUDED_TYPE_KEYS:
            continue
        if exp.id in completed_ids:
            continue
        if excluded_experiment_id is not None and exp.id == excluded_experiment_id:
            continue
        result.append(exp)
    return result


def difficulty_multiplier(level: str | None, difficulty: int) -> float:
    if not level:
        return 1.0
    return _DIFFICULTY_MULTIPLIERS.get(level, {}).get(difficulty, 1.0)


def score_personalized(
    candidates: Sequence[CandidateExperiment],
    *,
    mastered_concept_ids: Set[int],
    weak_concept_ids: Set[int],
    cf_max_scores: Mapping[int, float],
    follow_activity_counts: Mapping[int, int] | None = None,
    interest: UserInterest | None = None,
    user_id: int | None = None,
    post_concept_ids: Set[int] | None = None,
) -> list[ScoredCandidate]:
    """4신호 가중합 + 관심사·난이도 보정 점수를 계산한다."""
    use_post = bool(post_concept_ids)
    scored: list[ScoredCandidate] = []

    for exp in candidates:
        p = prereq_signal(exp, mastered_concept_ids)
        c = cf_signal(exp.id, cf_max_scores)
        follow_count = (
            max(0, int(follow_activity_counts.get(exp.id, 0))) if follow_activity_counts else 0
        )
        f = follow_signal(exp, follow_activity_counts, user_id=user_id)

        if use_post and post_concept_ids is not None:
            po = post_signal(exp, post_concept_ids)
            signals: dict[str, Any] = {
                "prereq": round(p, 4),
                "post": round(po, 4),
                "cf": round(c, 4),
                "follow": round(f, 4),
            }
            contributions = {
                "prereq": SIGNAL_WEIGHTS["prereq"] * p,
                "post": POST_SIGNAL_WEIGHT * po,
                "cf": SIGNAL_WEIGHTS["cf"] * c,
                "follow": SIGNAL_WEIGHTS["follow"] * f,
            }
        else:
            m = misconception_signal(exp, weak_concept_ids)
            signals = {
                "prereq": round(p, 4),
                "misconception": round(m, 4),
                "cf": round(c, 4),
                "follow": round(f, 4),
            }
            contributions = {
                "prereq": SIGNAL_WEIGHTS["prereq"] * p,
                "misconception": SIGNAL_WEIGHTS["misconception"] * m,
                "cf": SIGNAL_WEIGHTS["cf"] * c,
                "follow": SIGNAL_WEIGHTS["follow"] * f,
            }

        base = sum(contributions.values())
        building_boost = (
            float(interest.building_boost.get(exp.building_slug, 1.0)) if interest else 1.0
        )
        diff_mult = difficulty_multiplier(interest.level if interest else None, exp.difficulty)
        final_score = base * building_boost * diff_mult

        scored.append(
            ScoredCandidate(
                candidate=exp,
                score=final_score,
                signals=signals,
                contributions=contributions,
                is_cold_start=False,
                is_post_mode=use_post,
                follow_count=follow_count,
            )
        )

    return scored


def select_with_diversity(
    scored: Sequence[ScoredCandidate],
    *,
    limit: int,
    decay: float = DIVERSITY_DECAY,
) -> list[ScoredCandidate]:
    """탐욕적 다양성 보정(같은 연구동 선택마다 남은 후보 ×0.8) + 결정적 동점 정렬."""
    if limit <= 0 or not scored:
        return []

    remaining = list(scored)
    building_counts: dict[str, int] = defaultdict(int)
    selected: list[ScoredCandidate] = []

    while remaining and len(selected) < limit:
        best_idx = 0
        best_key: tuple[float, bool, int, str] | None = None
        best_eff = 0.0

        for idx, item in enumerate(remaining):
            eff_score = item.score * (decay ** building_counts[item.candidate.building_slug])
            key = (
                -round(eff_score, 12),
                not item.candidate.is_flagship,
                item.candidate.difficulty,
                item.candidate.slug,
            )
            if best_key is None or key < best_key:
                best_key = key
                best_idx = idx
                best_eff = eff_score

        picked = remaining.pop(best_idx)
        building_counts[picked.candidate.building_slug] += 1
        selected.append(replace(picked, score=round(best_eff, 6)))

    return selected

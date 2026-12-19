from __future__ import annotations

from collections.abc import Mapping, Sequence, Set

from apps.recommendations.engine.scoring import ScoredCandidate
from apps.recommendations.engine.signals import CandidateExperiment, UserInterest, post_signal

COLD_START_WEIGHTS = {
    "intro": 0.5,
    "popular": 0.3,
    "interest": 0.2,
}

POST_COLD_START_WEIGHTS = {
    "post": 0.5,
    "intro": 0.3,
    "popular": 0.2,
}


def score_cold_start(
    candidates: Sequence[CandidateExperiment],
    *,
    popularity_counts: Mapping[int, int],
    interest: UserInterest | None = None,
    post_concept_ids: Set[int] | None = None,
) -> list[ScoredCandidate]:
    """콜드 스타트(비로그인 또는 학습 기록 0건) 점수 계산."""
    use_post = bool(post_concept_ids)
    max_pop = max((popularity_counts.get(exp.id, 0) for exp in candidates), default=0)
    scored: list[ScoredCandidate] = []

    for exp in candidates:
        intro = 1.0 if (exp.difficulty == 1 or len(exp.prerequisites) == 0) else 0.0
        popular = (popularity_counts.get(exp.id, 0) / max_pop) if max_pop > 0 else 0.0

        if use_post and post_concept_ids is not None:
            po = post_signal(exp, post_concept_ids)
            contributions = {
                "post": POST_COLD_START_WEIGHTS["post"] * po,
                "intro": POST_COLD_START_WEIGHTS["intro"] * intro,
                "popular": POST_COLD_START_WEIGHTS["popular"] * popular,
            }
            signals = {
                "cold_start": {
                    "post": round(po, 4),
                    "intro": round(intro, 4),
                    "popular": round(popular, 4),
                }
            }
        else:
            interest_score = (
                1.0 if (interest and exp.building_slug in interest.preferred_buildings) else 0.0
            )
            contributions = {
                "intro": COLD_START_WEIGHTS["intro"] * intro,
                "popular": COLD_START_WEIGHTS["popular"] * popular,
                "interest": COLD_START_WEIGHTS["interest"] * interest_score,
            }
            signals = {
                "cold_start": {
                    "intro": round(intro, 4),
                    "popular": round(popular, 4),
                    "interest": round(interest_score, 4),
                }
            }

        scored.append(
            ScoredCandidate(
                candidate=exp,
                score=sum(contributions.values()),
                signals=signals,
                contributions=contributions,
                is_cold_start=True,
                is_post_mode=use_post,
            )
        )

    return scored

from __future__ import annotations

import pytest

from apps.recommendations.engine import (
    SIGNAL_WEIGHTS,
    CandidateExperiment,
    ConceptRef,
    UserInterest,
    cf_signal,
    filter_candidates,
    follow_signal,
    misconception_signal,
    post_signal,
    prereq_signal,
    score_cold_start,
    score_personalized,
    select_with_diversity,
)


def _cand(
    exp_id: int,
    slug: str,
    *,
    building: str = "os",
    type_key: str = "cpu_scheduler",
    difficulty: int = 1,
    is_flagship: bool = False,
    concepts: tuple[ConceptRef, ...] = (),
    prerequisites: tuple[ConceptRef, ...] = (),
) -> CandidateExperiment:
    return CandidateExperiment(
        id=exp_id,
        slug=slug,
        title=slug,
        building_slug=building,
        building_name=f"{building} 연구동",
        type_key=type_key,
        difficulty=difficulty,
        is_flagship=is_flagship,
        concepts=concepts,
        prerequisites=prerequisites,
    )


def test_signal_weights_sum_to_one() -> None:
    assert sum(SIGNAL_WEIGHTS.values()) == pytest.approx(1.0)


def test_individual_signals() -> None:
    c1 = ConceptRef(1, "process", "프로세스")
    c2 = ConceptRef(2, "thread", "스레드")
    c3 = ConceptRef(3, "lock", "락")
    c4 = ConceptRef(4, "sched", "CPU 스케줄링")

    intro_exp = _cand(1, "intro", concepts=(c1,), prerequisites=())
    assert prereq_signal(intro_exp, mastered_concept_ids=set()) == 0.5

    adv_exp = _cand(2, "adv", concepts=(c4, c3), prerequisites=(c1, c2, c3))
    assert prereq_signal(adv_exp, mastered_concept_ids={1, 2}) == pytest.approx(2 / 3)

    assert misconception_signal(adv_exp, weak_concept_ids={4}) == pytest.approx(0.5)
    assert misconception_signal(_cand(3, "empty"), weak_concept_ids={4}) == 0.0
    assert post_signal(adv_exp, post_concept_ids={4, 3}) == pytest.approx(1.0)
    assert cf_signal(2, {2: 0.82}) == pytest.approx(0.82)
    assert cf_signal(99, {2: 0.82}) == 0.0
    assert follow_signal(adv_exp, user_id=1) == 0.0


def test_personalized_scoring_interest_and_difficulty_boost() -> None:
    c1 = ConceptRef(1, "process", "프로세스")
    c2 = ConceptRef(2, "sched", "스케줄링")
    easy = _cand(1, "easy", building="os", difficulty=1, concepts=(c2,), prerequisites=(c1,))
    hard = _cand(2, "hard", building="network", difficulty=3, concepts=(c2,), prerequisites=(c1,))

    interest = UserInterest(
        preferred_buildings=frozenset({"os"}),
        building_boost={"os": 1.2},
        level="beginner",
    )
    scored = score_personalized(
        [easy, hard],
        mastered_concept_ids={1},
        weak_concept_ids={2},
        cf_max_scores={1: 0.5, 2: 0.5},
        interest=interest,
    )
    # base = 0.35*1 + 0.30*1 + 0.20*0.5 + 0 = 0.75
    assert scored[0].score == pytest.approx(0.75 * 1.2 * 1.2)
    assert scored[1].score == pytest.approx(0.75 * 1.0 * 0.8)
    assert set(scored[0].signals.keys()) == {"prereq", "misconception", "cf", "follow"}

    # context=post with T swaps misconception -> post
    post_scored = score_personalized(
        [easy],
        mastered_concept_ids={1},
        weak_concept_ids=set(),
        cf_max_scores={},
        post_concept_ids={2},
    )
    assert set(post_scored[0].signals.keys()) == {"prereq", "post", "cf", "follow"}
    assert post_scored[0].signals["post"] == 1.0


def test_filter_candidates_and_diversity_and_deterministic_tie_break() -> None:
    exps = [
        _cand(1, "done-exp", building="os"),
        _cand(2, "source-exp", building="os"),
        _cand(3, "cache-demo", building="control-room", type_key="cache_toggle"),
        _cand(4, "os-a", building="os", difficulty=1, is_flagship=True),
        _cand(5, "os-b", building="os", difficulty=1, is_flagship=False),
        _cand(6, "net-a", building="network", difficulty=1, is_flagship=False),
    ]
    filtered = filter_candidates(exps, completed_ids={1}, excluded_experiment_id=2)
    assert [e.slug for e in filtered] == ["os-a", "os-b", "net-a"]

    # os-a=0.90, os-b=0.85, net-a=0.80 -> after os-a, os-b decays to 0.68 < 0.80
    base = score_personalized(
        filtered,
        mastered_concept_ids=set(),
        weak_concept_ids=set(),
        cf_max_scores={4: 1.0, 5: 0.8, 6: 0.6},
    )
    # Force explicit scores to test diversity decay cleanly
    from dataclasses import replace

    forced = [
        replace(base[0], score=0.90),  # os-a
        replace(base[1], score=0.85),  # os-b
        replace(base[2], score=0.80),  # net-a
    ]
    picked = select_with_diversity(forced, limit=3)
    assert [p.candidate.slug for p in picked] == ["os-a", "net-a", "os-b"]

    # Tie breaking: flagship first -> lower difficulty -> slug asc
    tied = [
        replace(base[0], candidate=_cand(10, "b-easy", building="db", difficulty=1), score=0.5),
        replace(base[0], candidate=_cand(11, "a-hard", building="os", difficulty=3), score=0.5),
        replace(
            base[0],
            candidate=_cand(12, "z-flag", building="network", difficulty=2, is_flagship=True),
            score=0.5,
        ),
        replace(base[0], candidate=_cand(13, "a-easy", building="ds", difficulty=1), score=0.5),
    ]
    ordered = select_with_diversity(tied, limit=4)
    assert [p.candidate.slug for p in ordered] == ["z-flag", "a-easy", "b-easy", "a-hard"]


def test_cold_start_standard_and_post() -> None:
    c1 = ConceptRef(1, "index", "인덱스")
    e_intro_os = _cand(1, "os-intro", building="os", difficulty=1, concepts=(c1,))
    e_hard_db = _cand(
        2,
        "db-hard",
        building="db",
        difficulty=3,
        concepts=(c1,),
        prerequisites=(ConceptRef(9, "p", "p"),),
    )

    interest = UserInterest(
        preferred_buildings=frozenset({"os"}),
        building_boost={"os": 1.2},
        level="beginner",
    )
    standard = score_cold_start(
        [e_intro_os, e_hard_db],
        popularity_counts={1: 2, 2: 10},
        interest=interest,
    )
    # os-intro: 0.5*1 + 0.3*(2/10) + 0.2*1 = 0.76
    assert standard[0].score == pytest.approx(0.76)
    assert set(standard[0].signals["cold_start"].keys()) == {"intro", "popular", "interest"}
    # db-hard: 0.5*0 + 0.3*1 + 0.2*0 = 0.30
    assert standard[1].score == pytest.approx(0.30)

    # context=post with T -> 0.5*post + 0.3*intro + 0.2*popular (no interest)
    post_cs = score_cold_start(
        [e_intro_os, e_hard_db],
        popularity_counts={1: 2, 2: 10},
        interest=interest,
        post_concept_ids={1},
    )
    assert set(post_cs[0].signals["cold_start"].keys()) == {"post", "intro", "popular"}
    assert post_cs[0].score == pytest.approx(0.5 * 1.0 + 0.3 * 1.0 + 0.2 * 0.2)
    assert post_cs[1].score == pytest.approx(0.5 * 1.0 + 0.3 * 0.0 + 0.2 * 1.0)


def test_diversity_decay_exact_0_8_multiplier() -> None:
    from dataclasses import replace

    exps = [
        _cand(1, "os-1", building="os", difficulty=1),
        _cand(2, "os-2", building="os", difficulty=1),
        _cand(3, "os-3", building="os", difficulty=1),
        _cand(4, "net-1", building="network", difficulty=1),
    ]
    base = score_personalized(
        exps,
        mastered_concept_ids=set(),
        weak_concept_ids=set(),
        cf_max_scores={},
    )
    # os-1=1.00, os-2=0.95, net-1=0.80, os-3=0.90:
    # - 0.8이면 os-2는 0.95*0.8=0.76 < net-1(0.80)이라 net-1이 2위
    # - 0.9면 os-2가 0.95*0.9=0.855 > 0.80이라 순서·점수 모두 실패
    forced = [
        replace(base[0], score=1.00),  # os-1
        replace(base[1], score=0.95),  # os-2
        replace(base[2], score=0.90),  # os-3
        replace(base[3], score=0.80),  # net-1
    ]
    picked = select_with_diversity(forced, limit=4)
    assert [p.candidate.slug for p in picked] == ["os-1", "net-1", "os-2", "os-3"]
    assert picked[0].score == pytest.approx(1.00)
    assert picked[1].score == pytest.approx(0.80)
    assert picked[2].score == pytest.approx(0.95 * 0.8)
    assert picked[3].score == pytest.approx(0.90 * 0.8 * 0.8)


def test_follow_signal_saturation_and_personalized_weight() -> None:
    c_pre = ConceptRef(1, "pre", "선행")
    c_target = ConceptRef(2, "target", "대상")
    exp = _cand(10, "exp-follow", concepts=(c_target,), prerequisites=(c_pre,))

    assert follow_signal(exp, None) == 0.0
    assert follow_signal(exp, {}) == 0.0
    assert follow_signal(exp, {10: 0}) == 0.0
    assert follow_signal(exp, {10: 1}) == pytest.approx(1 / 3)
    assert follow_signal(exp, {10: 3}) == pytest.approx(1.0)
    assert follow_signal(exp, {10: 5}) == pytest.approx(1.0)

    scored_one = score_personalized(
        [exp],
        mastered_concept_ids=set(),
        weak_concept_ids=set(),
        cf_max_scores={},
        follow_activity_counts={10: 1},
    )[0]
    assert scored_one.follow_count == 1
    assert scored_one.signals["follow"] == pytest.approx(round(1 / 3, 4))
    assert scored_one.score == pytest.approx(0.15 * (1 / 3))

    scored_five = score_personalized(
        [exp],
        mastered_concept_ids=set(),
        weak_concept_ids=set(),
        cf_max_scores={},
        follow_activity_counts={10: 5},
    )[0]
    assert scored_five.follow_count == 5
    assert scored_five.signals["follow"] == 1.0
    assert scored_five.score == pytest.approx(0.15)

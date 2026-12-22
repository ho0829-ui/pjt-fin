from __future__ import annotations

import pytest

from apps.recommendations.engine import (
    CandidateExperiment,
    ConceptRef,
    UserInterest,
    build_reason,
    has_batchim,
    score_cold_start,
    score_personalized,
    with_josa,
)


def _cand(
    exp_id: int,
    *,
    slug: str = "exp",
    title: str = "실험",
    building_slug: str = "os",
    building_name: str = "운영체제 연구동",
    difficulty: int = 2,
    concepts: tuple[ConceptRef, ...] = (),
    prerequisites: tuple[ConceptRef, ...] = (),
) -> CandidateExperiment:
    return CandidateExperiment(
        id=exp_id,
        slug=slug,
        title=title,
        building_slug=building_slug,
        building_name=building_name,
        type_key="cpu_scheduler",
        difficulty=difficulty,
        is_flagship=False,
        concepts=concepts,
        prerequisites=prerequisites,
    )


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("프로세스", "프로세스를"),
        ("스케줄링", "스케줄링을"),
        ("해시 테이블", "해시 테이블을"),
        ("트랜잭션", "트랜잭션을"),
        ("인덱스", "인덱스를"),
        ("CPU", "CPU를"),
        ("SQL", "SQL을"),
        ("RAM", "RAM을"),
        ("Heap", "Heap을"),
        ("cwnd", "cwnd를"),
        ("Lock", "Lock을"),
        ("Stack", "Stack을"),
        ("Deadlock", "Deadlock을"),
        ("Paging", "Paging을"),
        ("Hashing", "Hashing을"),
        ("HTTP/2", "HTTP/2를"),
        ("HTTP/3", "HTTP/3을"),
        ("B+트리 (인덱스)", "B+트리 (인덱스)를"),
    ],
)
def test_with_josa_eul_reul(word: str, expected: str) -> None:
    assert with_josa(word, "을", "를") == expected


def test_with_josa_i_ga_and_has_batchim() -> None:
    assert has_batchim("프로세스") is False
    assert has_batchim("스케줄링") is True
    assert with_josa("프로세스", "이", "가") == "프로세스가"
    assert with_josa("스케줄링", "이", "가") == "스케줄링이"


def test_personalized_reason_prereq_with_prerequisites() -> None:
    proc = ConceptRef(id=1, slug="process", name="프로세스")
    sched = ConceptRef(id=2, slug="cpu-scheduling", name="CPU 스케줄링")
    exp = _cand(1, concepts=(sched,), prerequisites=(proc,))
    scored = score_personalized(
        [exp],
        mastered_concept_ids={1},
        weak_concept_ids=set(),
        cf_max_scores={},
    )[0]

    reason = build_reason(scored, mastered_concept_ids={1}, weak_concept_ids=set())
    assert reason == "프로세스를 끝냈으니 다음은 CPU 스케줄링"


def test_personalized_reason_prereq_names_first_unmastered_concept() -> None:
    """끝낸 선수 개념이 실험의 첫 개념이어도 "다음은" 뒤에는 아직 안 끝낸 첫 개념을 쓴다."""
    proc = ConceptRef(id=1, slug="process", name="프로세스")
    switch = ConceptRef(id=2, slug="context-switch", name="문맥 교환")
    sched = ConceptRef(id=3, slug="cpu-scheduling", name="CPU 스케줄링")
    rr = ConceptRef(id=4, slug="round-robin", name="라운드 로빈")
    exp = _cand(1, concepts=(proc, switch, sched, rr), prerequisites=(proc, switch))
    mastered = {1, 2}
    scored = score_personalized(
        [exp],
        mastered_concept_ids=mastered,
        weak_concept_ids=set(),
        cf_max_scores={},
    )[0]

    reason = build_reason(scored, mastered_concept_ids=mastered, weak_concept_ids=set())
    assert reason == "프로세스를 끝냈으니 다음은 CPU 스케줄링"


@pytest.mark.parametrize(
    ("prereq", "concepts", "expected"),
    [
        # 끝낸 선수 개념 = 실험의 유일한 개념
        (
            ConceptRef(id=1, slug="dns", name="DNS 이름 해석"),
            (ConceptRef(id=1, slug="dns", name="DNS 이름 해석"),),
            "DNS 이름 해석을 더 깊게 살펴봐요",
        ),
        # 선수 개념은 다르지만 실험의 개념을 모두 끝냄
        (
            ConceptRef(id=9, slug="process", name="프로세스"),
            (
                ConceptRef(id=1, slug="page", name="페이지 교체 알고리즘"),
                ConceptRef(id=2, slug="hash-table", name="해시 테이블"),
            ),
            "페이지 교체 알고리즘을 더 깊게 살펴봐요",
        ),
    ],
)
def test_personalized_reason_prereq_all_concepts_mastered(
    prereq: ConceptRef, concepts: tuple[ConceptRef, ...], expected: str
) -> None:
    exp = _cand(1, concepts=concepts, prerequisites=(prereq,))
    mastered = {prereq.id, *(c.id for c in concepts)}
    scored = score_personalized(
        [exp],
        mastered_concept_ids=mastered,
        weak_concept_ids=set(),
        cf_max_scores={},
    )[0]

    assert build_reason(scored, mastered_concept_ids=mastered, weak_concept_ids=set()) == expected


def test_personalized_reason_prereq_without_prerequisites() -> None:
    c1 = ConceptRef(id=1, slug="intro", name="입문")
    exp = _cand(1, difficulty=1, concepts=(c1,), prerequisites=())
    scored = score_personalized(
        [exp],
        mastered_concept_ids=set(),
        weak_concept_ids=set(),
        cf_max_scores={},
    )[0]

    reason = build_reason(scored, mastered_concept_ids=set(), weak_concept_ids=set())
    assert reason == "기초를 다지기 좋은 입문 실험이에요"


def test_personalized_reason_no_signal_beginner_experiment() -> None:
    """기록이 있는 사람에게는 맞는 신호가 없는 난이도 1 실험도 "처음"이라고 하지 않는다."""
    c1 = ConceptRef(id=1, slug="layer", name="네트워크 계층 모델")
    p1 = ConceptRef(id=2, slug="p1", name="선행")
    exp = _cand(1, difficulty=1, concepts=(c1,), prerequisites=(p1,))
    scored = score_personalized(
        [exp],
        mastered_concept_ids={9},
        weak_concept_ids=set(),
        cf_max_scores={},
    )[0]
    assert max(scored.contributions.values()) == 0

    reason = build_reason(scored, mastered_concept_ids={9}, weak_concept_ids=set())
    assert reason == "기초를 다지기 좋은 입문 실험이에요"


def test_personalized_reason_misconception() -> None:
    sched = ConceptRef(id=2, slug="scheduling", name="스케줄링")
    other = ConceptRef(id=9, slug="other", name="선행")
    exp = _cand(1, concepts=(sched,), prerequisites=(other,))
    scored = score_personalized(
        [exp],
        mastered_concept_ids=set(),
        weak_concept_ids={2},
        cf_max_scores={},
    )[0]

    reason = build_reason(scored, mastered_concept_ids=set(), weak_concept_ids={2})
    assert reason == "지난 퀴즈에서 틀린 스케줄링을 다시 다뤄요"


def test_personalized_reason_cf() -> None:
    c1 = ConceptRef(id=1, slug="c1", name="개념")
    p1 = ConceptRef(id=2, slug="p1", name="선행")
    exp = _cand(1, concepts=(c1,), prerequisites=(p1,))
    scored = score_personalized(
        [exp],
        mastered_concept_ids=set(),
        weak_concept_ids=set(),
        cf_max_scores={1: 0.9},
    )[0]

    reason = build_reason(scored, mastered_concept_ids=set(), weak_concept_ids=set())
    assert reason == "비슷한 연구원들이 다음에 한 실험이에요"


def test_personalized_reason_post_uses_first_matched_concept() -> None:
    c1 = ConceptRef(id=10, slug="hash-table", name="해시 테이블")
    c2 = ConceptRef(id=20, slug="collision", name="충돌")
    p1 = ConceptRef(id=99, slug="p1", name="선행")
    exp = _cand(1, concepts=(c1, c2), prerequisites=(p1,))
    scored = score_personalized(
        [exp],
        mastered_concept_ids=set(),
        weak_concept_ids=set(),
        cf_max_scores={},
        post_concept_ids={10, 20},
    )[0]

    reason = build_reason(
        scored,
        mastered_concept_ids=set(),
        weak_concept_ids=set(),
        post_concept_ids={10, 20},
    )
    assert reason == "이 글에서 다룬 해시 테이블을 직접 실험해 봐요"


def test_personalized_reason_all_zero_is_non_empty() -> None:
    c1 = ConceptRef(id=1, slug="c1", name="개념")
    p1 = ConceptRef(id=2, slug="p1", name="선행")
    exp = _cand(1, difficulty=3, concepts=(c1,), prerequisites=(p1,))
    scored = score_personalized(
        [exp],
        mastered_concept_ids=set(),
        weak_concept_ids=set(),
        cf_max_scores={},
    )[0]

    reason = build_reason(scored, mastered_concept_ids=set(), weak_concept_ids=set())
    assert reason != ""


def test_cold_start_reasons_interest_popular_intro() -> None:
    p1 = ConceptRef(id=1, slug="p1", name="선행")
    exp_interest = _cand(1, building_slug="os", building_name="운영체제 연구동", difficulty=2)
    exp_popular = _cand(
        2,
        building_slug="net",
        building_name="네트워크 연구동",
        difficulty=3,
        prerequisites=(p1,),
    )
    exp_intro = _cand(3, building_slug="db", building_name="DB 연구동", difficulty=1)

    interest = UserInterest(
        preferred_buildings=frozenset({"os"}),
        building_boost={"os": 1.2},
        level="beginner",
    )
    scored = score_cold_start(
        [exp_interest, exp_popular, exp_intro],
        popularity_counts={1: 1, 2: 10, 3: 0},
        interest=interest,
    )
    by_id = {s.candidate.id: s for s in scored}

    assert (
        build_reason(by_id[1], mastered_concept_ids=set(), weak_concept_ids=set())
        == "관심 있는 운영체제 연구동의 실험이에요"
    )
    assert (
        build_reason(by_id[2], mastered_concept_ids=set(), weak_concept_ids=set())
        == "많은 연구원이 해 본 실험이에요"
    )
    assert (
        build_reason(by_id[3], mastered_concept_ids=set(), weak_concept_ids=set())
        == "처음 시작하기 좋은 입문 실험이에요"
    )


def test_cold_start_post_reason_and_fallback() -> None:
    c1 = ConceptRef(id=1, slug="process", name="프로세스")
    p1 = ConceptRef(id=2, slug="p1", name="선행")
    exp_match = _cand(1, difficulty=2, concepts=(c1,), prerequisites=(p1,))
    exp_popular = _cand(2, difficulty=3, concepts=(), prerequisites=(p1,))
    exp_intro = _cand(3, difficulty=1, concepts=(), prerequisites=())

    scored = score_cold_start(
        [exp_match, exp_popular, exp_intro],
        popularity_counts={1: 0, 2: 10, 3: 0},
        post_concept_ids={1},
    )
    by_id = {s.candidate.id: s for s in scored}

    assert (
        build_reason(
            by_id[1],
            mastered_concept_ids=set(),
            weak_concept_ids=set(),
            post_concept_ids={1},
        )
        == "이 글에서 다룬 프로세스를 직접 실험해 봐요"
    )
    assert (
        build_reason(
            by_id[2],
            mastered_concept_ids=set(),
            weak_concept_ids=set(),
            post_concept_ids={1},
        )
        == "많은 연구원이 해 본 실험이에요"
    )
    assert (
        build_reason(
            by_id[3],
            mastered_concept_ids=set(),
            weak_concept_ids=set(),
            post_concept_ids={1},
        )
        == "처음 시작하기 좋은 입문 실험이에요"
    )


def test_personalized_reason_follow_count_and_priority_tie_break() -> None:
    c1 = ConceptRef(id=1, slug="c1", name="개념")
    p1 = ConceptRef(id=2, slug="p1", name="선행")
    exp = _cand(1, concepts=(c1,), prerequisites=(p1,))

    for count in (1, 3, 5):
        scored = score_personalized(
            [exp],
            mastered_concept_ids=set(),
            weak_concept_ids=set(),
            cf_max_scores={},
            follow_activity_counts={1: count},
        )[0]
        assert (
            build_reason(scored, mastered_concept_ids=set(), weak_concept_ids=set())
            == f"팔로우한 연구원 {count}명이 한 실험이에요"
        )

    # 동점(cf=0.75 -> 0.15 vs follow=1.0 -> 0.15)이면 기존 우선순위(cf > follow) 유지
    tied = score_personalized(
        [exp],
        mastered_concept_ids=set(),
        weak_concept_ids=set(),
        cf_max_scores={1: 0.75},
        follow_activity_counts={1: 3},
    )[0]
    assert (
        build_reason(tied, mastered_concept_ids=set(), weak_concept_ids=set())
        == "비슷한 연구원들이 다음에 한 실험이에요"
    )

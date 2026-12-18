from __future__ import annotations

from typing import Any

import pytest
from django.db import transaction
from rest_framework.test import APIClient

from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.common.cache import cache_off_key, invalidate
from apps.common.redis import get_redis
from apps.labs.models import (
    Experiment,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
)
from apps.quizzes.models import Question, QuestionKind, QuestionSource


def _seed_questions() -> tuple[Experiment, Question]:
    building = Building.objects.create(
        slug="os",
        kind=BuildingKind.LAB,
        name="운영체제 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-1",
        theme="engine_room",
        color="#F28C38",
        sort_order=1,
    )
    exp_type = ExperimentType.objects.create(
        key=ExperimentTypeKey.CPU_SCHEDULER,
        name="CPU 스케줄러",
        config_schema={"type": "object"},
        version=1,
    )
    pub_exp = Experiment.objects.create(
        slug="cpu-scheduling",
        building=building,
        type=exp_type,
        title="CPU 스케줄링 실험실",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    draft_exp = Experiment.objects.create(
        slug="draft-lab",
        building=building,
        type=exp_type,
        title="초안 실험",
        difficulty=1,
        status=ExperimentStatus.DRAFT,
    )

    q1 = Question.objects.create(
        experiment=pub_exp,
        key="q1",
        kind=QuestionKind.PREDICT,
        body="RR과 SJF 중 어느 쪽이 빠른가?",
        choices=["RR", "SJF", "같다"],
        answer="RR",
        hints=["힌트1", "힌트2", "힌트3"],
        explanation="호위 효과 때문이에요.",
        misconception="m1",
        source=QuestionSource.CONTENT,
        verified=True,
    )
    Question.objects.create(
        experiment=pub_exp,
        key="q2",
        kind=QuestionKind.OX,
        body="RR은 선점형인가?",
        choices=None,
        answer=True,
        hints=["선점 힌트1", "선점 힌트2", "선점 힌트3"],
        explanation="RR은 타임 퀀텀으로 선점합니다.",
        source=QuestionSource.CONTENT,
        verified=True,
    )
    # Must be excluded: ai_generated
    Question.objects.create(
        experiment=pub_exp,
        key="ai-0001",
        kind=QuestionKind.CHOICE,
        body="AI 생성 문제",
        choices=["A", "B"],
        answer="A",
        hints=["h1", "h2", "h3"],
        explanation="ai",
        source=QuestionSource.AI_GENERATED,
        verified=True,
    )
    # Must be excluded: unverified content question
    Question.objects.create(
        experiment=pub_exp,
        key="q3-unverified",
        kind=QuestionKind.OX,
        body="검증 전 문제",
        answer=False,
        source=QuestionSource.CONTENT,
        verified=False,
    )
    # Draft experiment question
    Question.objects.create(
        experiment=draft_exp,
        key="q1",
        kind=QuestionKind.OX,
        body="초안 문제",
        answer=True,
        source=QuestionSource.CONTENT,
        verified=True,
    )
    return pub_exp, q1


@pytest.mark.django_db
def test_experiment_questions_excludes_answers_hints_explanations_and_ai_questions() -> None:
    _seed_questions()
    client = APIClient()

    res = client.get("/api/v1/experiments/cpu-scheduling/questions")
    assert res.status_code == 200
    body = res.json()
    assert body["meta"] == {}
    questions = body["data"]["questions"]
    assert [q["key"] for q in questions] == ["q1", "q2"]

    for item in questions:
        assert set(item.keys()) == {"id", "key", "kind", "body", "choices"}
        assert "answer" not in item
        assert "explanation" not in item
        assert "hints" not in item
        assert "misconception" not in item

    # Draft or missing experiment -> 404 (D38)
    assert client.get("/api/v1/experiments/draft-lab/questions").status_code == 404
    assert client.get("/api/v1/experiments/unknown/questions").status_code == 404

    # Method restriction
    res_405 = client.post("/api/v1/experiments/cpu-scheduling/questions", {}, format="json")
    assert res_405.status_code == 405
    assert res_405.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.django_db
def test_experiment_questions_cache_hit_cache_off_and_invalidate(
    django_assert_num_queries: Any,
    django_capture_on_commit_callbacks: Any,
) -> None:
    _, q1 = _seed_questions()
    client = APIClient()

    first = client.get("/api/v1/experiments/cpu-scheduling/questions")
    assert first.status_code == 200
    assert first.json()["data"]["questions"][0]["body"] == "RR과 SJF 중 어느 쪽이 빠른가?"

    with django_assert_num_queries(0):
        second = client.get("/api/v1/experiments/cpu-scheduling/questions")
    assert second.status_code == 200
    assert second.json() == first.json()

    Question.objects.filter(pk=q1.pk).update(body="수정된 질문 본문")
    with django_assert_num_queries(0):
        stale = client.get("/api/v1/experiments/cpu-scheduling/questions")
    assert stale.json()["data"]["questions"][0]["body"] == "RR과 SJF 중 어느 쪽이 빠른가?"

    get_redis().set(cache_off_key(), "1", ex=30)
    bypassed = client.get("/api/v1/experiments/cpu-scheduling/questions")
    assert bypassed.json()["data"]["questions"][0]["body"] == "수정된 질문 본문"
    get_redis().delete(cache_off_key())

    with django_capture_on_commit_callbacks(execute=True):
        with transaction.atomic():
            Question.objects.filter(pk=q1.pk).update(body="무효화 후 질문 본문")
            transaction.on_commit(invalidate)

    refreshed = client.get("/api/v1/experiments/cpu-scheduling/questions")
    assert refreshed.json()["data"]["questions"][0]["body"] == "무효화 후 질문 본문"

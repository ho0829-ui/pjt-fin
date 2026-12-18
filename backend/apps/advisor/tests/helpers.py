from __future__ import annotations

import secrets
from typing import Any

from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.common.time import utc_now
from apps.labs.models import (
    Concept,
    ConceptOrigin,
    Experiment,
    ExperimentConcept,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
)
from apps.quizzes.models import (
    AttemptContext,
    Question,
    QuestionConcept,
    QuestionKind,
    QuestionSource,
    QuizAttempt,
)

CPU_SCHEDULER_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["algorithm", "quantum", "processes"],
    "properties": {
        "algorithm": {"type": "string", "enum": ["FCFS", "SJF", "RR"]},
        "quantum": {"type": "integer", "minimum": 1, "maximum": 20},
        "processes": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["id", "arrival", "burst"],
                "properties": {
                    "id": {"type": "string"},
                    "arrival": {"type": "integer", "minimum": 0},
                    "burst": {"type": "integer", "minimum": 1},
                },
            },
        },
    },
    "additionalProperties": False,
}

DEFAULT_CPU_CONFIG: dict[str, Any] = {
    "algorithm": "RR",
    "quantum": 2,
    "processes": [
        {"id": "P1", "arrival": 0, "burst": 8},
        {"id": "P2", "arrival": 1, "burst": 4},
    ],
}


def make_user(
    *,
    email: str | None = None,
    nickname: str | None = None,
    verified: bool = True,
    is_active: bool = True,
    deleted: bool = False,
) -> User:
    suffix = secrets.token_hex(4)
    user = User.objects.create_user(
        email=email or f"adv-{suffix}@example.com",
        password=secrets.token_urlsafe(12),
        nickname=nickname or f"u{suffix}",
    )
    changed_fields: list[str] = []
    if verified:
        user.email_verified_at = utc_now()
        changed_fields.append("email_verified_at")
    if not is_active:
        user.is_active = False
        changed_fields.append("is_active")
    if deleted:
        user.deleted_at = utc_now()
        changed_fields.append("deleted_at")
    if changed_fields:
        user.save(update_fields=changed_fields)
    return user


def auth_headers(user: User) -> dict[str, str]:
    token = str(AccessToken.for_user(user))
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def seed_lab_fixture(
    *,
    misconceptions: list[dict[str, Any]] | None = None,
    question_misconception: str | None = "rr-always-faster",
    experiment_status: str = ExperimentStatus.PUBLISHED,
    experiment_type_key: str = ExperimentTypeKey.CPU_SCHEDULER,
    base_config: dict[str, Any] | None = None,
    config_schema: dict[str, Any] | None = None,
    link_question_concepts: bool = True,
) -> dict[str, Any]:
    suffix = secrets.token_hex(3)
    building = Building.objects.create(
        slug=f"os-{suffix}",
        kind=BuildingKind.LAB,
        name="운영체제 연구동",
        status=BuildingStatus.OPEN,
        map_slot=1,
        theme="os",
        color="#3b82f6",
        sort_order=1,
    )
    exp_type, _ = ExperimentType.objects.get_or_create(
        key=experiment_type_key,
        defaults={
            "name": experiment_type_key,
            "config_schema": (CPU_SCHEDULER_SCHEMA if config_schema is None else config_schema),
            "version": 1,
        },
    )
    if config_schema is not None and exp_type.config_schema != config_schema:
        exp_type.config_schema = config_schema
        exp_type.save(update_fields=["config_schema", "updated_at"])

    default_misconceptions = (
        [
            {
                "id": "rr-always-faster",
                "text": "RR이 항상 SJF보다 평균 대기 시간이 짧다",
                "config": {
                    "algorithm": "RR",
                    "quantum": 1,
                },
            }
        ]
        if misconceptions is None
        else misconceptions
    )

    experiment = Experiment.objects.create(
        slug=f"cpu-sched-{suffix}",
        building=building,
        type=exp_type,
        title="CPU 스케줄링 실험",
        config=DEFAULT_CPU_CONFIG if base_config is None else base_config,
        misconceptions=default_misconceptions,
        is_flagship=True,
        difficulty=2,
        content="## 스케줄링 개요\n실험 본문",
        status=experiment_status,
        sort_order=1,
    )

    concept = Concept.objects.create(
        slug=f"cpu-scheduling-{suffix}",
        name="CPU 스케줄링",
        summary="프로세스 실행 순서를 결정합니다.",
        building=building,
        origin=ConceptOrigin.CONTENT,
    )
    ExperimentConcept.objects.create(experiment=experiment, concept=concept)

    question = Question.objects.create(
        experiment=experiment,
        key="q1",
        kind=QuestionKind.CHOICE,
        body="평균 대기 시간이 가장 짧은 알고리즘은?",
        choices=["FCFS", "SJF", "RR"],
        answer="SJF",
        hints=["짧은 작업 먼저 처리하면 어떨까요?", "SJF를 살펴보세요.", "정답은 SJF입니다."],
        explanation="비선점 기준 SJF가 평균 대기 시간을 최소화합니다.",
        misconception=question_misconception,
        source=QuestionSource.CONTENT,
        verified=True,
        golden_bell_ok=True,
    )
    if link_question_concepts:
        QuestionConcept.objects.create(question=question, concept=concept)

    return {
        "building": building,
        "exp_type": exp_type,
        "experiment": experiment,
        "concept": concept,
        "question": question,
    }


def make_attempt(
    *,
    user: User,
    question: Question,
    is_correct: bool,
    answer: Any = None,
    hint_level: int = 0,
    context: str = AttemptContext.EXPERIMENT,
) -> QuizAttempt:
    resolved_answer = (question.answer if is_correct else "RR") if answer is None else answer
    return QuizAttempt.objects.create(
        user=user,
        question=question,
        context=context,
        answer=resolved_answer,
        is_correct=is_correct,
        hint_level=hint_level,
    )

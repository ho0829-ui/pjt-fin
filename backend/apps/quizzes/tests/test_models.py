from __future__ import annotations

import secrets

import pytest
from django.core import serializers
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError

from apps.accounts.models import User
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.labs.models import (
    Concept,
    Experiment,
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
    QuestionSource,
    QuizAttempt,
)


def _create_experiment(slug: str = "cpu-scheduling") -> tuple[Building, ExperimentType, Experiment]:
    building = Building.objects.create(
        slug=f"bldg-{slug}",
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
    exp = Experiment.objects.create(
        slug=slug,
        building=building,
        type=exp_type,
        title="CPU 스케줄링 실험실",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    return building, exp_type, exp


def _create_user(email: str = "quizmodel@example.com", nickname: str = "quizusr") -> User:
    return User.objects.create_user(
        email=email,
        password=secrets.token_urlsafe(12),
        nickname=nickname,
    )


@pytest.mark.django_db
def test_question_and_question_concept_constraints_and_natural_keys() -> None:
    building, exp_type, exp = _create_experiment("cpu-scheduling")
    concept = Concept.objects.create(slug="round-robin", name="라운드 로빈", building=building)

    question = Question.objects.create(
        experiment=exp,
        key="q1",
        kind=QuestionKind.PREDICT,
        body="RR과 SJF 중 어느 쪽 평균 대기 시간이 짧은가?",
        choices=["RR", "SJF", "같다"],
        answer="RR",
        hints=["힌트 1", "힌트 2", "힌트 3"],
        explanation="호위 효과 때문이에요.",
        misconception="m1",
        source=QuestionSource.CONTENT,
        verified=True,
        golden_bell_ok=True,
    )
    q_concept = QuestionConcept.objects.create(question=question, concept=concept)

    assert question.natural_key() == ("cpu-scheduling", "q1")
    assert Question.objects.get_by_natural_key("cpu-scheduling", "q1").pk == question.pk
    assert q_concept.natural_key() == ("cpu-scheduling", "q1", "round-robin")
    assert (
        QuestionConcept.objects.get_by_natural_key("cpu-scheduling", "q1", "round-robin").pk
        == q_concept.pk
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        Question.objects.create(
            experiment=exp,
            key="q1",
            kind=QuestionKind.OX,
            body="중복 키",
            answer=True,
        )

    with pytest.raises(IntegrityError), transaction.atomic():
        QuestionConcept.objects.create(question=question, concept=concept)

    type_payload = serializers.serialize("json", [exp_type], use_natural_foreign_keys=True)
    payload = serializers.serialize(
        "json",
        [building, concept, exp, question, q_concept],
        use_natural_foreign_keys=True,
        use_natural_primary_keys=True,
    )

    QuestionConcept.objects.all().delete()
    Question.objects.all().delete()
    Experiment.objects.all().delete()
    Concept.objects.all().delete()
    ExperimentType.objects.all().delete()
    Building.objects.all().delete()

    for obj in serializers.deserialize("json", type_payload):
        obj.save()
    for obj in serializers.deserialize("json", payload):
        obj.save()

    reloaded = Question.objects.get_by_natural_key("cpu-scheduling", "q1")
    assert reloaded.answer == "RR"
    assert QuestionConcept.objects.get_by_natural_key("cpu-scheduling", "q1", "round-robin")


@pytest.mark.django_db
def test_protected_delete_on_question_with_attempts_and_experiment_with_progress() -> None:
    _, _, exp = _create_experiment("cpu-protect")
    user = _create_user()
    question = Question.objects.create(
        experiment=exp,
        key="q1",
        kind=QuestionKind.OX,
        body="O인가요?",
        answer=True,
        verified=True,
    )
    progress = ExperimentProgress.objects.create(
        user=user,
        experiment=exp,
        status=ProgressStatus.IN_PROGRESS,
        best_score=50,
        attempts=1,
    )
    attempt = QuizAttempt.objects.create(
        user=user,
        question=question,
        context=AttemptContext.EXPERIMENT,
        answer=True,
        is_correct=True,
        hint_level=1,
        elapsed_ms=1200,
    )

    assert progress.pk is not None
    assert attempt.pk is not None

    # D40: Cannot delete a question that has user attempts
    with pytest.raises(ProtectedError):
        question.delete()

    # Cannot delete an experiment referenced by progress/question
    with pytest.raises(ProtectedError):
        exp.delete()


@pytest.mark.django_db
def test_progress_and_attempt_constraints() -> None:
    _, _, exp = _create_experiment("cpu-constraints")
    user = _create_user(email="constraints@example.com", nickname="construsr")
    question = Question.objects.create(
        experiment=exp,
        key="q1",
        kind=QuestionKind.OX,
        body="O인가요?",
        answer=True,
        verified=True,
    )

    ExperimentProgress.objects.create(
        user=user,
        experiment=exp,
        status=ProgressStatus.IN_PROGRESS,
        best_score=100,
    )

    # Duplicate (user, experiment) violates UniqueConstraint
    with pytest.raises(IntegrityError), transaction.atomic():
        ExperimentProgress.objects.create(user=user, experiment=exp)

    # best_score > 100 violates CheckConstraint
    other_user = _create_user(email="other@example.com", nickname="otherusr")
    with pytest.raises(IntegrityError), transaction.atomic():
        ExperimentProgress.objects.create(
            user=other_user,
            experiment=exp,
            best_score=101,
        )

    # hint_level > 3 violates CheckConstraint
    with pytest.raises(IntegrityError), transaction.atomic():
        QuizAttempt.objects.create(
            user=user,
            question=question,
            context=AttemptContext.EXPERIMENT,
            answer=True,
            is_correct=True,
            hint_level=4,
        )

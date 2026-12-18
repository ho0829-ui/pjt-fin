from __future__ import annotations

import json
from typing import Any

from django.db import IntegrityError, transaction

from apps.accounts.models import User
from apps.common.exceptions import NotFound, ValidationFailed
from apps.common.tasks import publish_on_commit
from apps.common.time import utc_now
from apps.labs.models import Experiment, ExperimentStatus
from apps.quizzes.models import (
    AttemptContext,
    ExperimentProgress,
    ProgressStatus,
    Question,
    QuestionKind,
    QuestionSource,
    QuizAttempt,
)
from config import celery_app

LAST_STATE_MAX_BYTES = 4096
ALLOWED_PUT_PROGRESS_STATUSES = frozenset({ProgressStatus.IN_PROGRESS, ProgressStatus.COMPLETED})
ADVISOR_ATTEMPT_TASK_NAME = "advisor.run_for_attempt"
MAX_HINT_LEVEL = 3
_UNSET = object()


def get_published_experiment_or_404(slug: str) -> Experiment:
    experiment = (
        Experiment.objects.select_related("building")
        .filter(slug=slug, status=ExperimentStatus.PUBLISHED)
        .first()
    )
    if experiment is None:
        raise NotFound(message="실험을 찾을 수 없어요.")
    return experiment


def _contains_nul(value: Any) -> bool:
    stack: list[Any] = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if "\x00" in item:
                return True
        elif isinstance(item, dict):
            for key, val in item.items():
                if isinstance(key, str) and "\x00" in key:
                    return True
                stack.append(val)
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return False


def validate_last_state(last_state: Any, *, expected_type_key: str) -> dict[str, Any] | None:
    if last_state is None:
        return None
    if not isinstance(last_state, dict):
        raise ValidationFailed(
            details={"last_state": ["last_state는 JSON 객체 또는 null이어야 해요."]}
        )
    if _contains_nul(last_state):
        raise ValidationFailed(details={"last_state": ["last_state에 NUL 문자를 쓸 수 없어요."]})
    try:
        serialized = json.dumps(
            last_state,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValidationFailed(
            details={"last_state": ["JSON으로 직렬화할 수 없는 값이에요."]}
        ) from exc

    if len(serialized) > LAST_STATE_MAX_BYTES:
        raise ValidationFailed(
            details={"last_state": [f"last_state는 {LAST_STATE_MAX_BYTES}바이트를 넘을 수 없어요."]}
        )

    state_type = last_state.get("type")
    if not isinstance(state_type, str) or state_type != expected_type_key:
        raise ValidationFailed(
            details={"last_state": [f"last_state.type은 '{expected_type_key}'와 같아야 해요."]}
        )
    return last_state


def serialize_progress_payload(
    experiment: Experiment,
    progress: ExperimentProgress | None,
) -> dict[str, Any]:
    if progress is None:
        return {
            "experiment_id": experiment.id,
            "experiment_slug": experiment.slug,
            "status": ProgressStatus.NOT_STARTED.value,
            "best_score": None,
            "attempts": 0,
            "last_state": None,
            "last_visited_at": None,
            "updated_at": None,
        }
    return {
        "experiment_id": experiment.id,
        "experiment_slug": experiment.slug,
        "status": progress.status,
        "best_score": progress.best_score,
        "attempts": progress.attempts,
        "last_state": progress.last_state,
        "last_visited_at": progress.last_visited_at,
        "updated_at": progress.updated_at,
    }


def get_experiment_progress(*, user: User, experiment_slug: str) -> dict[str, Any]:
    experiment = get_published_experiment_or_404(experiment_slug)
    progress = ExperimentProgress.objects.filter(user=user, experiment=experiment).first()
    return serialize_progress_payload(experiment, progress)


def upsert_experiment_progress(
    *,
    user: User,
    experiment_slug: str,
    status: str,
    last_state: Any = _UNSET,
) -> dict[str, Any]:
    experiment = get_published_experiment_or_404(experiment_slug)
    if status not in ALLOWED_PUT_PROGRESS_STATUSES:
        raise ValidationFailed(
            details={"status": ["status는 'in_progress' 또는 'completed'만 허용돼요."]}
        )

    validated_state: dict[str, Any] | None | object = _UNSET
    if last_state is not _UNSET:
        validated_state = validate_last_state(last_state, expected_type_key=experiment.type_id)

    now = utc_now()
    with transaction.atomic():
        progress = (
            ExperimentProgress.objects.select_for_update()
            .filter(user=user, experiment=experiment)
            .first()
        )
        if progress is None:
            initial_state = None if validated_state is _UNSET else validated_state
            try:
                with transaction.atomic():
                    progress = ExperimentProgress.objects.create(
                        user=user,
                        experiment=experiment,
                        status=status,
                        last_state=initial_state,
                        last_visited_at=now,
                    )
                    return serialize_progress_payload(experiment, progress)
            except IntegrityError:
                progress = ExperimentProgress.objects.select_for_update().get(
                    user=user, experiment=experiment
                )

        # Status never regresses: completed stays completed even if in_progress arrives.
        next_status = (
            ProgressStatus.COMPLETED if progress.status == ProgressStatus.COMPLETED else status
        )
        update_fields = ["status", "last_visited_at", "updated_at"]
        progress.status = next_status
        progress.last_visited_at = now
        if validated_state is not _UNSET:
            progress.last_state = validated_state
            update_fields.append("last_state")
        progress.save(update_fields=update_fields)
        return serialize_progress_payload(experiment, progress)


def get_active_question_or_404(question_id: int) -> Question:
    question = (
        Question.objects.select_related("experiment")
        .filter(
            pk=question_id,
            verified=True,
            experiment__status=ExperimentStatus.PUBLISHED,
        )
        .first()
    )
    if question is None:
        raise NotFound(message="퀴즈를 찾을 수 없어요.")
    return question


def _grade_answer(question: Question, answer: Any) -> bool:
    if question.kind in (QuestionKind.PREDICT, QuestionKind.CHOICE):
        choices = question.choices if isinstance(question.choices, list) else []
        if not isinstance(answer, str) or answer not in choices:
            raise ValidationFailed(details={"answer": ["선택지에 있는 답안을 선택해 주세요."]})
        return answer == question.answer

    if question.kind == QuestionKind.OX:
        if not isinstance(answer, bool):
            raise ValidationFailed(details={"answer": ["OX 문제는 true 또는 false로 답해야 해요."]})
        return answer is bool(question.answer)

    raise ValidationFailed(details={"answer": ["지원하지 않는 문제 유형이에요."]})


def _recalculate_experiment_progress_on_attempt(
    *,
    user: User,
    experiment: Experiment,
    visited_at: Any,
) -> None:
    progress = (
        ExperimentProgress.objects.select_for_update()
        .filter(user=user, experiment=experiment)
        .first()
    )
    if progress is None:
        try:
            with transaction.atomic():
                progress = ExperimentProgress.objects.create(
                    user=user,
                    experiment=experiment,
                    status=ProgressStatus.IN_PROGRESS,
                    attempts=0,
                    last_visited_at=visited_at,
                )
        except IntegrityError:
            progress = ExperimentProgress.objects.select_for_update().get(
                user=user, experiment=experiment
            )

    progress.attempts += 1
    total_questions = Question.objects.filter(
        experiment=experiment,
        source=QuestionSource.CONTENT,
        verified=True,
    ).count()
    if total_questions == 0:
        progress.best_score = None
    else:
        correct_distinct = (
            QuizAttempt.objects.filter(
                user=user,
                question__experiment=experiment,
                question__source=QuestionSource.CONTENT,
                question__verified=True,
                context=AttemptContext.EXPERIMENT,
                is_correct=True,
            )
            .values("question_id")
            .distinct()
            .count()
        )
        progress.best_score = round(100 * correct_distinct / total_questions)

    if progress.status == ProgressStatus.NOT_STARTED:
        progress.status = ProgressStatus.IN_PROGRESS
    progress.last_visited_at = visited_at
    progress.save(
        update_fields=["status", "best_score", "attempts", "last_visited_at", "updated_at"]
    )


def submit_question_attempt(
    *,
    user: User | None,
    question_id: int,
    answer: Any,
    context: str,
    hint_level: int,
    elapsed_ms: int | None,
) -> dict[str, Any]:
    question = get_active_question_or_404(question_id)
    is_correct = _grade_answer(question, answer)
    misconception = None if is_correct else question.misconception

    if user is None:
        return {
            "attempt_id": None,
            "saved": False,
            "question_id": question.id,
            "is_correct": is_correct,
            "answer": question.answer,
            "explanation": question.explanation,
            "misconception": misconception,
            "created_at": utc_now(),
        }

    with transaction.atomic():
        attempt = QuizAttempt.objects.create(
            user=user,
            question=question,
            context=context,
            answer=answer,
            is_correct=is_correct,
            hint_level=hint_level,
            elapsed_ms=elapsed_ms,
        )
        if context == AttemptContext.EXPERIMENT:
            _recalculate_experiment_progress_on_attempt(
                user=user,
                experiment=question.experiment,
                visited_at=attempt.created_at,
            )
        if user.email_verified_at is not None:
            publish_on_commit(celery_app.signature(ADVISOR_ATTEMPT_TASK_NAME), attempt.id)

    return {
        "attempt_id": attempt.id,
        "saved": True,
        "question_id": question.id,
        "is_correct": is_correct,
        "answer": question.answer,
        "explanation": question.explanation,
        "misconception": misconception,
        "created_at": attempt.created_at,
    }


def get_question_hint(*, question_id: int, level: int) -> dict[str, Any]:
    if level < 1 or level > MAX_HINT_LEVEL:
        raise ValidationFailed(details={"level": ["힌트 단계는 1에서 3 사이의 정수여야 해요."]})

    question = get_active_question_or_404(question_id)
    hints = [str(item) for item in question.hints] if isinstance(question.hints, list) else []
    max_level = min(MAX_HINT_LEVEL, len(hints))
    if level > max_level:
        raise NotFound(message="해당 단계의 힌트가 없어요.")

    return {
        "question_id": question.id,
        "level": level,
        "hint": hints[level - 1],
        "max_level": max_level,
        "has_next": level < max_level,
    }

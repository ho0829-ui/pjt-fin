from __future__ import annotations

import json
from typing import Any

from django.db import IntegrityError, transaction

from apps.accounts.models import User
from apps.common.exceptions import NotFound, ValidationFailed
from apps.common.time import utc_now
from apps.labs.models import Experiment, ExperimentStatus
from apps.quizzes.models import ExperimentProgress, ProgressStatus

LAST_STATE_MAX_BYTES = 4096
ALLOWED_PUT_PROGRESS_STATUSES = frozenset({ProgressStatus.IN_PROGRESS, ProgressStatus.COMPLETED})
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


def validate_last_state(last_state: Any, *, expected_type_key: str) -> dict[str, Any] | None:
    if last_state is None:
        return None
    if not isinstance(last_state, dict):
        raise ValidationFailed(
            details={"last_state": ["last_state는 JSON 객체 또는 null이어야 해요."]}
        )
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

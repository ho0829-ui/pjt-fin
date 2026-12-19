from __future__ import annotations

import json
from typing import Any

from django.db import transaction
from django.db.models import QuerySet

from apps.accounts.models import User
from apps.advisor.configs import validate_config
from apps.common.exceptions import Conflict, ErrorCode, NotFound, ValidationFailed
from apps.common.ratelimit import RateLimitResult
from apps.conference.models import (
    ALLOWED_SUBMISSION_TYPE_KEYS,
    CONFIG_MAX_BYTES,
    Submission,
    SubmissionLike,
    SubmissionStatus,
)
from apps.conference.permissions import is_active_user, is_admin_user
from apps.labs.models import ExperimentType
from apps.lounge.services import enforce_community_write_limit

_EDITABLE_STATUSES = frozenset({SubmissionStatus.REVIEWING, SubmissionStatus.REJECTED})


def validate_submission_config(*, type_key: str, config: Any) -> ExperimentType:
    """Validate allowed type_key, config dict/size (<=4096B), and ExperimentType JSON Schema."""
    if type_key not in ALLOWED_SUBMISSION_TYPE_KEYS:
        raise ValidationFailed(details={"type_key": ["허용된 시뮬레이터 실험 타입이 아니에요."]})

    if not isinstance(config, dict):
        raise ValidationFailed(details={"config": ["설정은 JSON 객체여야 해요."]})

    encoded = json.dumps(config, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > CONFIG_MAX_BYTES:
        raise ValidationFailed(
            details={"config": [f"설정은 {CONFIG_MAX_BYTES:,}바이트 이하만 제출할 수 있어요."]}
        )

    exp_type = ExperimentType.objects.filter(pk=type_key).first()
    if (
        exp_type is None
        or not isinstance(exp_type.config_schema, dict)
        or not exp_type.config_schema
    ):
        raise ValidationFailed(details={"type_key": ["이 실험 타입은 아직 제출할 수 없어요."]})

    schema_errors = validate_config(exp_type.config_schema, config)
    if schema_errors:
        raise ValidationFailed(details={"config": schema_errors})

    return exp_type


def create_submission(
    *,
    user: User,
    title: str,
    abstract: str,
    type_key: str,
    config: dict[str, Any],
) -> tuple[Submission, RateLimitResult | None]:
    exp_type = validate_submission_config(type_key=type_key, config=config)
    rl = enforce_community_write_limit(user)
    submission = Submission.objects.create(
        user=user,
        title=title,
        abstract=abstract,
        type=exp_type,
        config=config,
        status=SubmissionStatus.REVIEWING,
    )
    return submission, rl


def get_submission_for_viewer(*, submission_id: int, viewer: Any) -> tuple[Submission, bool, bool]:
    """Return (submission, liked_by_me, include_review_note) or raise 404."""
    submission = Submission.objects.select_related("user").filter(pk=submission_id).first()
    if submission is None:
        raise NotFound(message="제출물을 찾을 수 없어요.")

    viewer_user = viewer if isinstance(viewer, User) else None
    is_owner = viewer_user is not None and submission.user_id == viewer_user.pk
    viewer_is_admin = is_admin_user(viewer_user)

    if submission.status == SubmissionStatus.ACCEPTED:
        if not is_active_user(submission.user) and not viewer_is_admin:
            raise NotFound(message="제출물을 찾을 수 없어요.")
    elif not (is_owner or viewer_is_admin):
        raise NotFound(message="제출물을 찾을 수 없어요.")

    liked_by_me = (
        SubmissionLike.objects.filter(submission_id=submission.pk, user_id=viewer_user.pk).exists()
        if viewer_user is not None
        else False
    )
    include_review_note = is_owner or viewer_is_admin
    return submission, liked_by_me, include_review_note


def update_submission(
    *,
    user: User,
    submission_id: int,
    changes: dict[str, Any],
) -> Submission:
    with transaction.atomic():
        submission = Submission.objects.select_for_update().filter(pk=submission_id).first()
        if submission is None or submission.user_id != user.pk:
            raise NotFound(message="제출물을 찾을 수 없어요.")
        if submission.status not in _EDITABLE_STATUSES:
            raise Conflict(
                code=ErrorCode.INVALID_STATE,
                message="검토 중이거나 반려된 제출물만 수정할 수 있어요.",
            )

        if "type_key" in changes or "config" in changes:
            effective_type_key = changes.get("type_key", submission.type_id)
            effective_config = changes.get("config", submission.config)
            exp_type = validate_submission_config(
                type_key=effective_type_key,
                config=effective_config,
            )
            submission.type = exp_type
            submission.config = effective_config

        if "title" in changes:
            submission.title = changes["title"]
        if "abstract" in changes:
            submission.abstract = changes["abstract"]

        submission.status = SubmissionStatus.REVIEWING
        submission.review_note = ""
        submission.save(
            update_fields=[
                "title",
                "abstract",
                "type",
                "config",
                "status",
                "review_note",
                "updated_at",
            ]
        )

    return Submission.objects.select_related("user").get(pk=submission_id)


def delete_submission(*, user: User, submission_id: int) -> None:
    with transaction.atomic():
        submission = Submission.objects.select_for_update().filter(pk=submission_id).first()
        if submission is None or submission.user_id != user.pk:
            raise NotFound(message="제출물을 찾을 수 없어요.")
        if submission.status not in _EDITABLE_STATUSES:
            raise Conflict(
                code=ErrorCode.INVALID_STATE,
                message="검토 중이거나 반려된 제출물만 삭제할 수 있어요.",
            )
        submission.delete()


def list_my_submissions(*, user: User) -> QuerySet[Submission]:
    return Submission.objects.filter(user=user)

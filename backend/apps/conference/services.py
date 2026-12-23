from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import BooleanField, Exists, F, OuterRef, QuerySet, Value
from django.db.models.functions import Lower
from rest_framework import serializers as drf_serializers

from apps.accounts.models import User
from apps.advisor.configs import validate_config
from apps.common.exceptions import Conflict, ErrorCode, NotFound, ValidationFailed
from apps.common.ratelimit import RateLimitResult
from apps.conference.models import (
    ALLOWED_SUBMISSION_TYPE_KEYS,
    CONFIG_MAX_BYTES,
    Follow,
    Submission,
    SubmissionLike,
    SubmissionStatus,
)
from apps.conference.permissions import is_active_user, is_admin_user
from apps.labs.models import Experiment, ExperimentStatus, ExperimentType
from apps.lounge.services import create_discussion_post, enforce_community_write_limit
from apps.quizzes.models import ExperimentProgress, ProgressStatus

_EDITABLE_STATUSES = frozenset({SubmissionStatus.REVIEWING, SubmissionStatus.REJECTED})


def validate_submission_config(*, type_key: str, config: Any) -> ExperimentType:
    """Validate allowed type_key, config dict/size (<=4096B), and ExperimentType JSON Schema."""
    if type_key not in ALLOWED_SUBMISSION_TYPE_KEYS:
        raise ValidationFailed(details={"type_key": ["허용된 시뮬레이터 실험 타입이 아니에요."]})

    if not isinstance(config, dict):
        raise ValidationFailed(details={"config": ["설정은 JSON 객체여야 해요."]})

    serialized = json.dumps(config, ensure_ascii=False, separators=(",", ":"))
    try:
        encoded = serialized.encode("utf-8")
    except UnicodeEncodeError:  # 짝 없는 서로게이트(`\ud800`)
        encoded = None
    # PostgreSQL jsonb는 NUL도 저장하지 못한다. 글자로 쓴 `\\u0000`은 괜찮으므로 `\\`를 먼저 뺀다
    if encoded is None or "\\u0000" in serialized.replace("\\\\", ""):
        raise ValidationFailed(details={"config": ["설정에 저장할 수 없는 글자가 있어요."]})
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
    submission = Submission.objects.select_related("user", "post").filter(pk=submission_id).first()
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
                message="검수 중이거나 반려된 제출물만 수정할 수 있어요.",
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

    return Submission.objects.select_related("user", "post").get(pk=submission_id)


def delete_submission(*, user: User, submission_id: int) -> None:
    with transaction.atomic():
        submission = Submission.objects.select_for_update().filter(pk=submission_id).first()
        if submission is None or submission.user_id != user.pk:
            raise NotFound(message="제출물을 찾을 수 없어요.")
        if submission.status not in _EDITABLE_STATUSES:
            raise Conflict(
                code=ErrorCode.INVALID_STATE,
                message="검수 중이거나 반려된 제출물만 삭제할 수 있어요.",
            )
        submission.delete()


def list_my_submissions(*, user: User) -> QuerySet[Submission]:
    return Submission.objects.select_related("post").filter(user=user)


def annotate_liked_by_me(qs: QuerySet[Submission], viewer: Any) -> QuerySet[Submission]:
    if isinstance(viewer, User):
        return qs.annotate(
            liked_by_me=Exists(
                SubmissionLike.objects.filter(
                    submission_id=OuterRef("pk"),
                    user_id=viewer.pk,
                )
            )
        )
    return qs.annotate(liked_by_me=Value(False, output_field=BooleanField()))


def list_gallery_submissions(*, type_key: str | None, viewer: Any) -> QuerySet[Submission]:
    qs = Submission.objects.select_related("user").filter(
        status=SubmissionStatus.ACCEPTED,
        user__is_active=True,
        user__deleted_at__isnull=True,
    )
    if type_key:
        qs = qs.filter(type_id=type_key)
    return annotate_liked_by_me(qs, viewer)


def _ensure_likeable_submission(submission_id: int) -> None:
    exists = Submission.objects.filter(
        pk=submission_id,
        status=SubmissionStatus.ACCEPTED,
        user__is_active=True,
        user__deleted_at__isnull=True,
    ).exists()
    if not exists:
        raise NotFound(message="제출물을 찾을 수 없어요.")


def like_submission(*, user: User, submission_id: int) -> tuple[bool, int]:
    """Like an accepted submission idempotently; returns (created, like_count)."""
    _ensure_likeable_submission(submission_id)
    try:
        with transaction.atomic():
            SubmissionLike.objects.create(submission_id=submission_id, user=user)
            Submission.objects.filter(pk=submission_id).update(like_count=F("like_count") + 1)
            created = True
    except IntegrityError:
        created = False
    like_count = Submission.objects.values_list("like_count", flat=True).get(pk=submission_id)
    return created, int(like_count)


def unlike_submission(*, user: User, submission_id: int) -> None:
    """Remove like on an accepted submission idempotently (floor at 0)."""
    _ensure_likeable_submission(submission_id)
    with transaction.atomic():
        deleted, _ = SubmissionLike.objects.filter(
            submission_id=submission_id,
            user=user,
        ).delete()
        if deleted:
            Submission.objects.filter(pk=submission_id, like_count__gt=0).update(
                like_count=F("like_count") - 1
            )


def get_active_researcher_by_nickname(nickname: str) -> User:
    normalized = nickname.strip().lower()
    if not normalized:
        raise NotFound(message="연구원을 찾을 수 없어요.")
    user = (
        User.objects.filter(is_active=True, deleted_at__isnull=True)
        .alias(_lower_nick=Lower("nickname"))
        .filter(_lower_nick=normalized)
        .first()
    )
    if user is None:
        raise NotFound(message="연구원을 찾을 수 없어요.")
    return user


def _active_followers_count(target: User) -> int:
    return Follow.objects.filter(
        following=target,
        follower__is_active=True,
        follower__deleted_at__isnull=True,
    ).count()


def _active_following_count(target: User) -> int:
    return Follow.objects.filter(
        follower=target,
        following__is_active=True,
        following__deleted_at__isnull=True,
    ).count()


def get_researcher_profile(*, nickname: str, viewer: Any) -> dict[str, Any]:
    target = get_active_researcher_by_nickname(nickname)
    viewer_user = viewer if isinstance(viewer, User) else None

    total_published = Experiment.objects.filter(status=ExperimentStatus.PUBLISHED).count()
    completed_published = ExperimentProgress.objects.filter(
        user=target,
        status=ProgressStatus.COMPLETED,
        experiment__status=ExperimentStatus.PUBLISHED,
    ).count()

    accepted_qs = annotate_liked_by_me(
        Submission.objects.select_related("user").filter(
            user=target,
            status=SubmissionStatus.ACCEPTED,
        ),
        viewer,
    ).order_by("-created_at", "-id")[:6]

    is_following = (
        Follow.objects.filter(follower=viewer_user, following=target).exists()
        if viewer_user is not None
        else None
    )
    is_me = viewer_user is not None and viewer_user.pk == target.pk

    return {
        "nickname": target.nickname,
        "joined_at": target.created_at,
        "progress": {
            "completed": completed_published,
            "total": total_published,
        },
        "accepted_submissions": list(accepted_qs),
        "followers_count": _active_followers_count(target),
        "following_count": _active_following_count(target),
        "is_following": is_following,
        "is_me": is_me,
    }


def follow_researcher(*, user: User, nickname: str) -> tuple[bool, int]:
    """Follow an active researcher idempotently; returns (created, followers_count)."""
    target = get_active_researcher_by_nickname(nickname)
    if target.pk == user.pk:
        raise ValidationFailed(details={"nickname": ["자기 자신은 팔로우할 수 없어요."]})
    try:
        with transaction.atomic():
            Follow.objects.create(follower=user, following=target)
            created = True
    except IntegrityError:
        created = False
    return created, _active_followers_count(target)


def unfollow_researcher(*, user: User, nickname: str) -> None:
    """Unfollow an active researcher idempotently."""
    target = get_active_researcher_by_nickname(nickname)
    Follow.objects.filter(follower=user, following=target).delete()


def list_my_following(*, user: User) -> QuerySet[Follow]:
    return Follow.objects.filter(
        follower=user,
        following__is_active=True,
        following__deleted_at__isnull=True,
    ).annotate(researcher_nickname=F("following__nickname"))


def list_my_followers(*, user: User) -> QuerySet[Follow]:
    return Follow.objects.filter(
        following=user,
        follower__is_active=True,
        follower__deleted_at__isnull=True,
    ).annotate(researcher_nickname=F("follower__nickname"))


def list_admin_submissions(*, status_filter: str) -> QuerySet[Submission]:
    return Submission.objects.select_related("user", "post").filter(status=status_filter)


def review_submission(
    *,
    submission_id: int,
    decision: str,
    review_note: str,
    expected_updated_at: datetime | None = None,
) -> Submission:
    """Accept or reject a reviewing submission atomically; creates 1:1 lounge post on accept."""
    with transaction.atomic():
        submission = (
            Submission.objects.select_for_update(of=("self",))
            .select_related("user")
            .filter(pk=submission_id)
            .first()
        )
        if submission is None:
            raise NotFound(message="제출물을 찾을 수 없어요.")
        if submission.status != SubmissionStatus.REVIEWING:
            raise Conflict(
                code=ErrorCode.INVALID_STATE,
                message="검수 중인 제출물만 검수할 수 있어요.",
            )
        if expected_updated_at is not None and submission.updated_at != expected_updated_at:
            current_iso = drf_serializers.DateTimeField().to_representation(submission.updated_at)
            raise Conflict(
                code=ErrorCode.INVALID_STATE,
                message="검수하는 동안 내용이 바뀌었어요. 다시 확인해 주세요.",
                details={"updated_at": current_iso},
            )
        if decision == SubmissionStatus.ACCEPTED and not is_active_user(submission.user):
            raise Conflict(
                code=ErrorCode.INVALID_STATE,
                message="탈퇴한 사용자의 제출물은 채택할 수 없어요.",
            )

        submission.status = decision
        submission.review_note = review_note
        submission.save(update_fields=["status", "review_note", "updated_at"])

        if decision == SubmissionStatus.ACCEPTED:
            post = create_discussion_post(
                user=submission.user,
                title=f"[학회] {submission.title}",
                body=f"{submission.abstract}\n\n[학회장에서 보기](/conference/{submission.id})",
            )
            submission.post = post
            submission.save(update_fields=["post", "updated_at"])

    return Submission.objects.select_related("user", "post").get(pk=submission_id)

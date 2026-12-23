from __future__ import annotations

from typing import Any

from drf_spectacular.extensions import OpenApiSerializerExtension, OpenApiSerializerFieldExtension
from drf_spectacular.plumbing import ResolvedComponent
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.conference.models import (
    ALLOWED_SUBMISSION_TYPE_KEYS,
    GALLERY_ABSTRACT_EXCERPT_LENGTH,
    REVIEW_NOTE_MAX_LENGTH,
    SUBMISSION_ABSTRACT_MAX_LENGTH,
    SUBMISSION_TITLE_MAX_LENGTH,
    Submission,
    SubmissionStatus,
)
from apps.conference.permissions import is_active_user
from apps.lounge.excerpt import make_excerpt


def _reject_nul(value: str) -> str:
    if "\x00" in value:
        raise serializers.ValidationError("NUL 문자는 쓸 수 없어요.")
    return value


def _reject_whitespace_only(value: str) -> str:
    if not value.strip():
        raise serializers.ValidationError("내용을 입력해 주세요.")
    return value


class _RequiredTextField(serializers.CharField):
    def __init__(self, *, max_length: int, trim_whitespace: bool = True, **kwargs: Any) -> None:
        super().__init__(
            max_length=max_length,
            min_length=1,
            allow_blank=False,
            trim_whitespace=trim_whitespace,
            validators=[_reject_nul, _reject_whitespace_only],
            **kwargs,
        )


class _SubmissionStatusField(serializers.CharField):
    """Read-only submission status field mapped to SubmissionStatusEnum in OpenAPI."""


class _SubmissionStatusFieldExtension(OpenApiSerializerFieldExtension):
    target_class = "apps.conference.serializers._SubmissionStatusField"

    def map_serializer_field(self, auto_schema: Any, direction: str) -> dict[str, Any]:
        component = ResolvedComponent(
            name="SubmissionStatusEnum",
            type=ResolvedComponent.SCHEMA,
            object="SubmissionStatusEnum",
            schema={
                "type": "string",
                "enum": list(SubmissionStatus.values),
            },
        )
        auto_schema.registry.register_on_missing(component)
        return dict(component.ref)


def _validate_type_key_choice(value: str) -> str:
    if value not in ALLOWED_SUBMISSION_TYPE_KEYS:
        raise serializers.ValidationError("허용된 시뮬레이터 실험 타입이 아니에요.")
    return value


def _validate_config_object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise serializers.ValidationError("설정은 JSON 객체여야 해요.")
    return value


# --- requests ------------------------------------------------------------------------------


class SubmissionGalleryQuerySerializer(serializers.Serializer):
    sort = serializers.ChoiceField(
        choices=[("latest", "latest"), ("likes", "likes")],
        required=False,
        default="latest",
    )
    type_key = serializers.CharField(
        max_length=50,
        required=False,
        validators=[_validate_type_key_choice],
    )


class SubmissionCreateSerializer(serializers.Serializer):
    title = _RequiredTextField(max_length=SUBMISSION_TITLE_MAX_LENGTH)
    abstract = _RequiredTextField(
        max_length=SUBMISSION_ABSTRACT_MAX_LENGTH,
        trim_whitespace=False,
    )
    type_key = serializers.CharField(
        max_length=50,
        validators=[_validate_type_key_choice],
    )
    config = serializers.JSONField(allow_null=False)

    def validate_config(self, value: Any) -> dict[str, Any]:
        return _validate_config_object(value)


class SubmissionUpdateSerializer(serializers.Serializer):
    title = _RequiredTextField(max_length=SUBMISSION_TITLE_MAX_LENGTH, required=False)
    abstract = _RequiredTextField(
        max_length=SUBMISSION_ABSTRACT_MAX_LENGTH,
        trim_whitespace=False,
        required=False,
    )
    type_key = serializers.CharField(
        max_length=50,
        validators=[_validate_type_key_choice],
        required=False,
    )
    config = serializers.JSONField(allow_null=False, required=False)

    def validate_config(self, value: Any) -> dict[str, Any]:
        return _validate_config_object(value)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("바꿀 항목을 하나 이상 보내 주세요.")
        return attrs


# --- responses -----------------------------------------------------------------------------


class ConferenceAuthorSerializer(serializers.Serializer):
    nickname = serializers.CharField()


def serialize_author(user: Any) -> dict[str, str] | None:
    if not is_active_user(user):
        return None
    return {"nickname": user.nickname}


def serialize_live_post_id(obj: Submission) -> int | None:
    if obj.post_id is None:
        return None
    post = obj.post
    if post is None or post.deleted_at is not None:
        return None
    return obj.post_id


def _abstract_excerpt(abstract: str) -> str:
    """마크다운 기호를 뺀 설명 앞부분. 잘리면 말줄임표까지 120자다."""
    plain = make_excerpt(abstract, len(abstract))
    if len(plain) <= GALLERY_ABSTRACT_EXCERPT_LENGTH:
        return plain
    return plain[: GALLERY_ABSTRACT_EXCERPT_LENGTH - 1].rstrip() + "…"


class SubmissionGalleryItemSerializer(serializers.ModelSerializer):
    type_key = serializers.CharField(source="type_id", read_only=True)
    abstract = serializers.SerializerMethodField()
    author = serializers.SerializerMethodField()
    like_count = serializers.IntegerField(read_only=True)
    liked_by_me = serializers.BooleanField(read_only=True)

    class Meta:
        model = Submission
        fields = [
            "id",
            "title",
            "abstract",
            "type_key",
            "author",
            "like_count",
            "liked_by_me",
            "created_at",
        ]

    def get_abstract(self, obj: Submission) -> str:
        return _abstract_excerpt(obj.abstract)

    @extend_schema_field(ConferenceAuthorSerializer(allow_null=True))
    def get_author(self, obj: Submission) -> dict[str, str] | None:
        return serialize_author(obj.user)


class SubmissionLikeResultSerializer(serializers.Serializer):
    liked = serializers.BooleanField()
    like_count = serializers.IntegerField()


class SubmissionDetailSerializer(serializers.ModelSerializer):
    type_key = serializers.CharField(source="type_id", read_only=True)
    config = serializers.JSONField(read_only=True)
    status = _SubmissionStatusField(read_only=True)
    author = serializers.SerializerMethodField()
    like_count = serializers.IntegerField(read_only=True)
    liked_by_me = serializers.SerializerMethodField()
    post_id = serializers.SerializerMethodField()
    review_note = serializers.CharField(required=False)

    class Meta:
        model = Submission
        fields = [
            "id",
            "title",
            "abstract",
            "type_key",
            "config",
            "status",
            "author",
            "like_count",
            "liked_by_me",
            "post_id",
            "review_note",
            "created_at",
            "updated_at",
        ]

    @extend_schema_field(ConferenceAuthorSerializer(allow_null=True))
    def get_author(self, obj: Submission) -> dict[str, str] | None:
        return serialize_author(obj.user)

    def get_liked_by_me(self, obj: Submission) -> bool:
        return bool(self.context.get("liked_by_me", False))

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_post_id(self, obj: Submission) -> int | None:
        return serialize_live_post_id(obj)

    def to_representation(self, instance: Submission) -> dict[str, Any]:
        data = super().to_representation(instance)
        if not self.context.get("include_review_note", False):
            data.pop("review_note", None)
        return data


class MySubmissionItemSerializer(serializers.ModelSerializer):
    type_key = serializers.CharField(source="type_id", read_only=True)
    status = _SubmissionStatusField(read_only=True)
    abstract = serializers.SerializerMethodField()
    review_note = serializers.CharField(read_only=True)
    post_id = serializers.SerializerMethodField()
    like_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Submission
        fields = [
            "id",
            "title",
            "abstract",
            "type_key",
            "status",
            "review_note",
            "post_id",
            "like_count",
            "created_at",
            "updated_at",
        ]

    def get_abstract(self, obj: Submission) -> str:
        return _abstract_excerpt(obj.abstract)

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_post_id(self, obj: Submission) -> int | None:
        return serialize_live_post_id(obj)


class ResearcherProgressSummarySerializer(serializers.Serializer):
    completed = serializers.IntegerField()
    total = serializers.IntegerField()


class ResearcherProfileSerializer(serializers.Serializer):
    nickname = serializers.CharField()
    joined_at = serializers.DateTimeField()
    progress = ResearcherProgressSummarySerializer()
    accepted_submissions = SubmissionGalleryItemSerializer(many=True)
    followers_count = serializers.IntegerField()
    following_count = serializers.IntegerField()
    is_following = serializers.BooleanField(allow_null=True)
    is_me = serializers.BooleanField()


class FollowResultSerializer(serializers.Serializer):
    following = serializers.BooleanField()
    followers_count = serializers.IntegerField()


class FollowResearcherItemSerializer(serializers.Serializer):
    nickname = serializers.CharField(source="researcher_nickname", read_only=True)
    followed_at = serializers.DateTimeField(source="created_at", read_only=True)


_ADMIN_LIST_STATUSES = frozenset(
    {
        SubmissionStatus.REVIEWING,
        SubmissionStatus.ACCEPTED,
        SubmissionStatus.REJECTED,
    }
)
_ADMIN_REVIEW_DECISIONS = frozenset(
    {
        SubmissionStatus.ACCEPTED,
        SubmissionStatus.REJECTED,
    }
)


class AdminSubmissionListQuerySerializer(serializers.Serializer):
    status = serializers.CharField(
        required=False,
        allow_blank=True,
        default=SubmissionStatus.REVIEWING,
        help_text="reviewing | accepted | rejected",
    )

    def validate_status(self, value: str) -> str:
        if value == "":
            return SubmissionStatus.REVIEWING
        if value not in _ADMIN_LIST_STATUSES:
            raise serializers.ValidationError("reviewing, accepted, rejected 중 하나여야 해요.")
        return value


class AdminSubmissionReviewSerializer(serializers.Serializer):
    status = serializers.CharField(help_text="accepted | rejected")
    review_note = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=REVIEW_NOTE_MAX_LENGTH,
        trim_whitespace=False,
        validators=[_reject_nul],
    )
    expected_updated_at = serializers.DateTimeField(
        required=False,
        allow_null=True,
        default=None,
    )

    @property
    def partial(self) -> bool:
        # PATCH /admin/submissions/{id} always requires `status`; avoid Patched* schema split.
        return False

    @partial.setter
    def partial(self, value: bool) -> None:
        del value

    def validate_status(self, value: str) -> str:
        if value not in _ADMIN_REVIEW_DECISIONS:
            raise serializers.ValidationError("accepted 또는 rejected만 선택할 수 있어요.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs.get("status") == SubmissionStatus.REJECTED:
            if not (attrs.get("review_note") or "").strip():
                raise serializers.ValidationError(
                    {"review_note": ["반려 사유를 1자 이상 입력해 주세요."]}
                )
        return attrs


class AdminSubmissionReviewSerializerExtension(OpenApiSerializerExtension):
    """Emit a dedicated non-Patched request schema with required enum status."""

    target_class = "apps.conference.serializers.AdminSubmissionReviewSerializer"

    def get_name(self, auto_schema: Any, direction: str) -> str:
        return "AdminSubmissionReviewRequest"

    def map_serializer(self, auto_schema: Any, direction: str) -> dict[str, Any]:
        status_enum = ResolvedComponent(
            name="AdminSubmissionReviewStatusEnum",
            type=ResolvedComponent.SCHEMA,
            object="AdminSubmissionReviewStatusEnum",
            schema={
                "type": "string",
                "enum": [SubmissionStatus.ACCEPTED.value, SubmissionStatus.REJECTED.value],
            },
        )
        auto_schema.registry.register_on_missing(status_enum)
        return {
            "type": "object",
            "required": ["status"],
            "properties": {
                "status": {
                    **dict(status_enum.ref),
                    "description": "accepted | rejected",
                },
                "review_note": {
                    "type": "string",
                    "maxLength": REVIEW_NOTE_MAX_LENGTH,
                    "description": "반려 시 1자 이상 필수",
                },
                "expected_updated_at": {
                    "type": "string",
                    "format": "date-time",
                    "nullable": True,
                    "description": "검수 시작 시 조회한 updated_at (불일치 시 409)",
                },
            },
        }


class AdminSubmissionSerializer(serializers.ModelSerializer):
    type_key = serializers.CharField(source="type_id", read_only=True)
    config = serializers.JSONField(read_only=True)
    status = _SubmissionStatusField(read_only=True)
    review_note = serializers.CharField(read_only=True)
    author = serializers.SerializerMethodField()
    post_id = serializers.SerializerMethodField()
    like_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Submission
        fields = [
            "id",
            "title",
            "abstract",
            "type_key",
            "config",
            "status",
            "review_note",
            "post_id",
            "author",
            "like_count",
            "created_at",
            "updated_at",
        ]

    @extend_schema_field(ConferenceAuthorSerializer(allow_null=True))
    def get_author(self, obj: Submission) -> dict[str, str] | None:
        return serialize_author(obj.user)

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_post_id(self, obj: Submission) -> int | None:
        return serialize_live_post_id(obj)

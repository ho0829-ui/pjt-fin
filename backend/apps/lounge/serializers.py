from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.lounge.excerpt import make_excerpt
from apps.lounge.models import (
    COMMENT_BODY_MAX_LENGTH,
    POST_BODY_MAX_LENGTH,
    POST_TITLE_MAX_LENGTH,
    Comment,
    Post,
    PostCategory,
)
from apps.lounge.simulator_state import validate_simulator_state

EXCERPT_LENGTH = 120


def _reject_nul(value: str) -> str:
    if "\x00" in value:
        raise serializers.ValidationError("NUL 문자는 쓸 수 없어요.")
    return value


def _reject_whitespace_only(value: str) -> str:
    if not value.strip():
        raise serializers.ValidationError("내용을 입력해 주세요.")
    return value


class _TextField(serializers.CharField):
    def __init__(self, *, max_length: int, trim_whitespace: bool = True, **kwargs: Any) -> None:
        super().__init__(
            max_length=max_length,
            min_length=1,
            allow_blank=False,
            trim_whitespace=trim_whitespace,
            validators=[_reject_nul, _reject_whitespace_only],
            **kwargs,
        )


class _SimulatorStateField(serializers.JSONField):
    def to_internal_value(self, data: Any) -> Any:
        value = super().to_internal_value(data)
        errors = validate_simulator_state(value)
        if errors:
            raise serializers.ValidationError(errors)
        return value


# --- requests ------------------------------------------------------------------------------


class PostCreateSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=PostCategory.choices)
    title = _TextField(max_length=POST_TITLE_MAX_LENGTH)
    body = _TextField(max_length=POST_BODY_MAX_LENGTH, trim_whitespace=False)
    simulator_state = _SimulatorStateField(required=False, allow_null=True, default=None)


class PostUpdateSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=PostCategory.choices, required=False)
    title = _TextField(max_length=POST_TITLE_MAX_LENGTH, required=False)
    body = _TextField(max_length=POST_BODY_MAX_LENGTH, trim_whitespace=False, required=False)
    simulator_state = _SimulatorStateField(required=False, allow_null=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("바꿀 항목을 하나 이상 보내 주세요.")
        return attrs


class CommentCreateSerializer(serializers.Serializer):
    body = _TextField(max_length=COMMENT_BODY_MAX_LENGTH, trim_whitespace=False)
    parent_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, default=None)


class CommentUpdateSerializer(serializers.Serializer):
    body = _TextField(max_length=COMMENT_BODY_MAX_LENGTH, trim_whitespace=False)


class AcceptedCommentRequestSerializer(serializers.Serializer):
    comment_id = serializers.IntegerField(min_value=1)


class PostListQuerySerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=PostCategory.choices, required=False)
    q = serializers.CharField(required=False, max_length=100, allow_blank=True)
    author = serializers.CharField(required=False, max_length=40, allow_blank=True)
    tag = serializers.CharField(required=False, allow_blank=True)

    def validate_tag(self, value: str) -> str:
        # PostTag needs labs.Concept / labs.Experiment (F-LAB). Until then reject explicitly
        # instead of silently returning unfiltered results (D63).
        raise serializers.ValidationError("태그 필터는 아직 준비 중이에요.")

    def validate_q(self, value: str) -> str:
        return _reject_nul(value.strip())


# --- responses -----------------------------------------------------------------------------


class AuthorSerializer(serializers.Serializer):
    nickname = serializers.CharField()


def _author(user: Any) -> dict[str, Any] | None:
    if user is None or getattr(user, "deleted_at", None) is not None or not user.is_active:
        return None
    return {"nickname": user.nickname}


class PostListItemSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()
    excerpt = serializers.SerializerMethodField()
    has_simulator_state = serializers.SerializerMethodField()
    is_answered = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = [
            "id",
            "category",
            "title",
            "excerpt",
            "author",
            "like_count",
            "comment_count",
            "view_count",
            "has_simulator_state",
            "is_answered",
            "created_at",
        ]

    @extend_schema_field(AuthorSerializer(allow_null=True))
    def get_author(self, obj: Post) -> dict[str, Any] | None:
        return _author(obj.user)

    def get_excerpt(self, obj: Post) -> str:
        return make_excerpt(obj.body, EXCERPT_LENGTH)

    def get_has_simulator_state(self, obj: Post) -> bool:
        return obj.simulator_state is not None

    def get_is_answered(self, obj: Post) -> bool:
        return obj.accepted_comment_id is not None


class PostDetailSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()
    view_count = serializers.SerializerMethodField()
    liked_by_me = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = [
            "id",
            "category",
            "title",
            "body",
            "simulator_state",
            "author",
            "accepted_comment_id",
            "like_count",
            "comment_count",
            "view_count",
            "liked_by_me",
            "is_mine",
            "created_at",
            "updated_at",
        ]

    @extend_schema_field(AuthorSerializer(allow_null=True))
    def get_author(self, obj: Post) -> dict[str, Any] | None:
        return _author(obj.user)

    def get_view_count(self, obj: Post) -> int:
        return obj.view_count + int(self.context.get("pending_views", 0))

    @extend_schema_field(serializers.BooleanField(allow_null=True))
    def get_liked_by_me(self, obj: Post) -> bool | None:
        return self.context.get("liked_by_me")

    def get_is_mine(self, obj: Post) -> bool:
        user_id = self.context.get("user_id")
        return user_id is not None and obj.user_id == user_id


class CommentSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()
    body = serializers.SerializerMethodField()
    is_deleted = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = [
            "id",
            "post_id",
            "parent_id",
            "author",
            "body",
            "is_deleted",
            "created_at",
            "updated_at",
        ]

    @extend_schema_field(AuthorSerializer(allow_null=True))
    def get_author(self, obj: Comment) -> dict[str, Any] | None:
        if obj.deleted_at is not None:
            return None
        return _author(obj.user)

    def get_body(self, obj: Comment) -> str:
        return "" if obj.deleted_at is not None else obj.body

    def get_is_deleted(self, obj: Comment) -> bool:
        return obj.deleted_at is not None


class LikeResultSerializer(serializers.Serializer):
    liked = serializers.BooleanField()
    like_count = serializers.IntegerField()

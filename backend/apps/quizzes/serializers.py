from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.quizzes.models import AttemptContext, ExperimentProgress, Question, QuizAttempt


class StrictIntegerField(serializers.IntegerField):
    """IntegerField that rejects JSON booleans (True/False)."""

    def to_internal_value(self, data: Any) -> int:
        if isinstance(data, bool):
            self.fail("invalid")
        return super().to_internal_value(data)


class QuestionPublicItemSerializer(serializers.ModelSerializer[Question]):
    """Public question item omitting answer, explanation, hints, and misconception."""

    kind = serializers.ChoiceField(choices=["choice", "predict", "ox"], read_only=True)

    class Meta:
        model = Question
        fields = ("id", "key", "kind", "body", "choices")


class ExperimentQuestionsResponseSerializer(serializers.Serializer[dict[str, Any]]):
    questions = QuestionPublicItemSerializer(many=True)


class ExperimentProgressUpdateSerializer(serializers.Serializer[dict[str, Any]]):
    status = serializers.CharField(help_text="in_progress | completed")
    last_state = serializers.JSONField(required=False, allow_null=True)

    def validate_status(self, value: str) -> str:
        if value not in {"in_progress", "completed"}:
            raise serializers.ValidationError("status는 'in_progress' 또는 'completed'만 허용돼요.")
        return value


class ExperimentProgressSerializer(serializers.Serializer[dict[str, Any]]):
    experiment_id = serializers.IntegerField()
    experiment_slug = serializers.CharField()
    status = serializers.CharField(help_text="not_started | in_progress | completed")
    best_score = serializers.IntegerField(allow_null=True, min_value=0, max_value=100)
    attempts = serializers.IntegerField(min_value=0)
    last_state = serializers.JSONField(allow_null=True)
    last_visited_at = serializers.DateTimeField(allow_null=True)
    updated_at = serializers.DateTimeField(allow_null=True)


class QuestionAttemptRequestSerializer(serializers.Serializer[dict[str, Any]]):
    answer = serializers.JSONField(allow_null=False)
    context = serializers.ChoiceField(
        choices=AttemptContext.values,
        default=AttemptContext.EXPERIMENT.value,
    )
    hint_level = StrictIntegerField(min_value=0, max_value=3, default=0)
    elapsed_ms = StrictIntegerField(
        min_value=0,
        max_value=2_147_483_647,
        required=False,
        allow_null=True,
        default=None,
    )


class QuestionAttemptResultSerializer(serializers.Serializer[dict[str, Any]]):
    attempt_id = serializers.IntegerField(allow_null=True)
    saved = serializers.BooleanField()
    question_id = serializers.IntegerField()
    is_correct = serializers.BooleanField()
    answer = serializers.JSONField()
    explanation = serializers.CharField()
    misconception = serializers.CharField(allow_null=True)
    created_at = serializers.DateTimeField()


class QuestionHintResponseSerializer(serializers.Serializer[dict[str, Any]]):
    question_id = serializers.IntegerField()
    level = serializers.IntegerField(min_value=1, max_value=3)
    hint = serializers.CharField()
    max_level = serializers.IntegerField(min_value=1, max_value=3)
    has_next = serializers.BooleanField()


class MyProgressItemSerializer(serializers.ModelSerializer[ExperimentProgress]):
    experiment_id = serializers.IntegerField(read_only=True)
    experiment_slug = serializers.CharField(source="experiment.slug", read_only=True)
    building_slug = serializers.CharField(source="experiment.building.slug", read_only=True)
    status = serializers.CharField(
        read_only=True,
        help_text="not_started | in_progress | completed",
    )

    concept_slugs = serializers.SerializerMethodField(
        help_text="이 실험의 개념 slug 목록(정렬)",
    )

    class Meta:
        model = ExperimentProgress
        fields = (
            "experiment_id",
            "experiment_slug",
            "building_slug",
            "status",
            "best_score",
            "attempts",
            "last_visited_at",
            "concept_slugs",
        )

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_concept_slugs(self, obj: ExperimentProgress) -> list[str]:
        return sorted(ec.concept.slug for ec in obj.experiment.experiment_concepts.all())


class MyProgressResponseSerializer(serializers.Serializer[dict[str, Any]]):
    progress = MyProgressItemSerializer(many=True)


class MyAttemptItemSerializer(serializers.ModelSerializer[QuizAttempt]):
    question_id = serializers.IntegerField(read_only=True)
    question_key = serializers.CharField(source="question.key", read_only=True)
    question_body = serializers.CharField(source="question.body", read_only=True)
    experiment_slug = serializers.CharField(source="question.experiment.slug", read_only=True)
    experiment_title = serializers.CharField(source="question.experiment.title", read_only=True)
    building_slug = serializers.CharField(
        source="question.experiment.building.slug",
        read_only=True,
    )
    context = serializers.ChoiceField(choices=AttemptContext.values, read_only=True)

    class Meta:
        model = QuizAttempt
        fields = (
            "id",
            "question_id",
            "question_key",
            "question_body",
            "experiment_slug",
            "experiment_title",
            "building_slug",
            "context",
            "answer",
            "is_correct",
            "hint_level",
            "elapsed_ms",
            "created_at",
        )


class MyLabPercentSerializer(serializers.Serializer[dict[str, Any]]):
    completed = serializers.IntegerField(min_value=0)
    total = serializers.IntegerField(min_value=0)
    percent = serializers.IntegerField(min_value=0, max_value=100)


class MyLabBuildingProgressSerializer(MyLabPercentSerializer):
    slug = serializers.CharField()
    name = serializers.CharField()


class MyLabProgressSerializer(serializers.Serializer[dict[str, Any]]):
    overall = MyLabPercentSerializer()
    buildings = MyLabBuildingProgressSerializer(many=True)


class MyLabRecentExperimentSerializer(serializers.Serializer[dict[str, Any]]):
    slug = serializers.CharField()
    title = serializers.CharField()
    building_slug = serializers.CharField()
    status = serializers.CharField(help_text="not_started | in_progress | completed")
    best_score = serializers.IntegerField(allow_null=True)
    last_visited_at = serializers.DateTimeField()


class MyLabWeakConceptSerializer(serializers.Serializer[dict[str, Any]]):
    slug = serializers.CharField()
    name = serializers.CharField()
    wrong_count = serializers.IntegerField(min_value=1)
    last_wrong_at = serializers.DateTimeField()


class MyLabSummarySerializer(serializers.Serializer[dict[str, Any]]):
    progress = MyLabProgressSerializer()
    recent_experiments = MyLabRecentExperimentSerializer(many=True)
    weak_concepts = MyLabWeakConceptSerializer(many=True)
    due_reviews_count = serializers.IntegerField(min_value=0)
    posts_count = serializers.IntegerField(min_value=0)
    following_count = serializers.IntegerField(min_value=0)
    followers_count = serializers.IntegerField(min_value=0)

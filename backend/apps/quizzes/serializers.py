from __future__ import annotations

from typing import Any

from rest_framework import serializers

from apps.quizzes.models import AttemptContext, Question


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

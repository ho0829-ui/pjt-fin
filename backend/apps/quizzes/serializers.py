from __future__ import annotations

from typing import Any

from rest_framework import serializers

from apps.quizzes.models import Question


class QuestionPublicItemSerializer(serializers.ModelSerializer[Question]):
    """Public question item omitting answer, explanation, hints, and misconception."""

    kind = serializers.ChoiceField(choices=["choice", "predict", "ox"], read_only=True)

    class Meta:
        model = Question
        fields = ("id", "key", "kind", "body", "choices")


class ExperimentQuestionsResponseSerializer(serializers.Serializer[dict[str, Any]]):
    questions = QuestionPublicItemSerializer(many=True)

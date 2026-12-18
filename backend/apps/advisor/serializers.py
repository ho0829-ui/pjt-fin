from __future__ import annotations

from typing import Any

from rest_framework import serializers

from apps.advisor.models import Assignment, AssignmentStatus
from apps.quizzes.models import AttemptContext


class AdvisorQuestionItemSerializer(serializers.Serializer[dict[str, Any]]):
    """Public confirmation/review question item (omits answer, explanation, hints)."""

    id = serializers.IntegerField()
    key = serializers.CharField()
    kind = serializers.ChoiceField(choices=["choice", "predict", "ox"])
    body = serializers.CharField()
    choices = serializers.ListField(
        child=serializers.CharField(),
        allow_null=True,
    )
    context = serializers.ChoiceField(choices=AttemptContext.values)


class AdvisorAssignmentItemSerializer(serializers.ModelSerializer[Assignment]):
    experiment_id = serializers.IntegerField(read_only=True)
    experiment_slug = serializers.CharField(source="experiment.slug", read_only=True)
    experiment_title = serializers.CharField(source="experiment.title", read_only=True)
    building_slug = serializers.CharField(source="experiment.building.slug", read_only=True)
    type_key = serializers.CharField(source="experiment.type_id", read_only=True)
    kind = serializers.CharField(read_only=True, help_text="misconception_lab | review")
    status = serializers.CharField(read_only=True, help_text="assigned | done | expired")

    class Meta:
        model = Assignment
        fields = (
            "id",
            "experiment_id",
            "experiment_slug",
            "experiment_title",
            "building_slug",
            "type_key",
            "kind",
            "misconception",
            "reason",
            "status",
            "due_at",
            "created_at",
            "updated_at",
        )


class AdvisorAssignmentDetailSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.IntegerField()
    experiment_id = serializers.IntegerField()
    experiment_slug = serializers.CharField()
    experiment_title = serializers.CharField()
    building_slug = serializers.CharField()
    type_key = serializers.CharField()
    kind = serializers.CharField(help_text="misconception_lab | review")
    misconception_id = serializers.CharField(allow_null=True)
    misconception = serializers.CharField(allow_null=True)
    reason = serializers.CharField()
    status = serializers.CharField(help_text="assigned | done | expired")
    due_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()
    simulator_config = serializers.JSONField()
    questions = AdvisorQuestionItemSerializer(many=True)


class AdvisorAssignmentPatchSerializer(serializers.Serializer[dict[str, Any]]):
    status = serializers.CharField(
        required=True,
        allow_null=False,
        allow_blank=False,
        help_text="Only 'done' is allowed.",
    )

    def validate_status(self, value: str) -> str:
        if value != AssignmentStatus.DONE.value:
            raise serializers.ValidationError("status는 'done'만 허용돼요.")
        return value


class ReviewExperimentRefSerializer(serializers.Serializer[dict[str, Any]]):
    slug = serializers.CharField()
    title = serializers.CharField()
    type_key = serializers.CharField()


class TodayReviewItemSerializer(serializers.Serializer[dict[str, Any]]):
    concept_id = serializers.IntegerField()
    concept_slug = serializers.CharField()
    concept_name = serializers.CharField()
    building_slug = serializers.CharField(allow_null=True)
    next_review_at = serializers.DateTimeField()
    interval_days = serializers.IntegerField(min_value=1)
    streak = serializers.IntegerField(min_value=0)
    overdue = serializers.BooleanField()
    experiments = ReviewExperimentRefSerializer(many=True)
    questions = AdvisorQuestionItemSerializer(many=True)


class TodayReviewsResponseSerializer(serializers.Serializer[dict[str, Any]]):
    service_date = serializers.DateField()
    total = serializers.IntegerField(min_value=0)
    reviews = TodayReviewItemSerializer(many=True)

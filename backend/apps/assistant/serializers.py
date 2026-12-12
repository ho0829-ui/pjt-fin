from __future__ import annotations

from rest_framework import serializers


class AiUsageSerializer(serializers.Serializer):
    used_today = serializers.IntegerField(min_value=0)
    daily_limit = serializers.IntegerField(min_value=0)
    remaining = serializers.IntegerField(min_value=0)
    ai_mode = serializers.ChoiceField(choices=["mock", "live"])
    budget_exceeded = serializers.BooleanField()


class LlmCheckItemSerializer(serializers.Serializer):
    name = serializers.ChoiceField(
        choices=["config", "connection", "chat", "streaming", "embedding"]
    )
    ok = serializers.BooleanField()
    latency_ms = serializers.IntegerField(min_value=0, allow_null=True)
    detail = serializers.CharField()
    skipped = serializers.BooleanField(default=False)
    expected_dimensions = serializers.IntegerField(
        min_value=1, allow_null=True, required=False, default=None
    )
    actual_dimensions = serializers.IntegerField(
        min_value=1, allow_null=True, required=False, default=None
    )
    reasoning_tokens = serializers.IntegerField(
        min_value=0, allow_null=True, required=False, default=None
    )
    reason = serializers.ChoiceField(
        choices=[
            "auth",
            "model_not_found",
            "unsupported_parameter",
            "timeout",
            "upstream_error",
            "config_missing",
            "dimension_mismatch",
        ],
        allow_null=True,
        required=False,
        default=None,
    )


class AdminAiCheckSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    ai_mode = serializers.ChoiceField(choices=["mock", "live"])
    checked_at = serializers.DateTimeField()
    checks = LlmCheckItemSerializer(many=True)

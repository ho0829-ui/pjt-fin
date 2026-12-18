from __future__ import annotations

from typing import Any

from rest_framework import serializers

from apps.assistant.content_sync import SLUG_RE


class StrictBooleanField(serializers.BooleanField):
    """BooleanField that only accepts JSON booleans (True/False)."""

    def to_internal_value(self, data: Any) -> bool:
        if not isinstance(data, bool):
            self.fail("invalid", input=data)
        return data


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


class ContentSyncLastResultSerializer(serializers.Serializer):
    message_id = serializers.CharField()
    status = serializers.CharField(help_text="ok | invalid | conflict")
    finished_at = serializers.DateTimeField()
    only = serializers.CharField(allow_null=True)
    force = serializers.BooleanField()
    requested_by = serializers.CharField(allow_null=True)
    total_changes = serializers.IntegerField(min_value=0)
    warnings = serializers.IntegerField(min_value=0)
    errors = serializers.IntegerField(min_value=0)


class ContentSyncFailureSerializer(serializers.Serializer):
    message_id = serializers.CharField()
    reason = serializers.CharField()
    failed_at = serializers.CharField()
    only = serializers.CharField(allow_null=True)
    requested_by = serializers.CharField(allow_null=True)


class ContentSyncStatusSerializer(serializers.Serializer):
    pending = serializers.IntegerField(min_value=0)
    last_result = ContentSyncLastResultSerializer(allow_null=True)
    recent_failures = ContentSyncFailureSerializer(many=True)


class ContentSyncRequestSerializer(serializers.Serializer):
    only = serializers.CharField(
        required=False,
        allow_null=True,
        default=None,
        max_length=64,
        help_text="특정 건물 slug만 동기화할 때 지정 (생략 또는 null이면 전체)",
    )
    force = StrictBooleanField(
        required=False,
        default=False,
        help_text="true면 content_hash가 같아도 전체를 다시 동기화",
    )

    def validate_only(self, value: str | None) -> str | None:
        if value is None:
            return None
        if not SLUG_RE.fullmatch(value):
            raise serializers.ValidationError("only는 소문자 slug 형식이어야 해요.")
        return value


class ContentSyncAcceptedSerializer(serializers.Serializer):
    message_id = serializers.CharField()
    requested_at = serializers.DateTimeField()
    only = serializers.CharField(allow_null=True)
    force = serializers.BooleanField()

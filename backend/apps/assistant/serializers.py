from __future__ import annotations

import json
from typing import Any

from rest_framework import serializers

from apps.assistant.chat import MAX_QUESTION_CHARS, MAX_SIMULATOR_STATE_BYTES
from apps.assistant.content_sync import SLUG_RE
from apps.assistant.models import Message, MessageRole
from apps.labs.models import ExperimentTypeKey


class StrictBooleanField(serializers.BooleanField):
    """BooleanField that only accepts JSON booleans (True/False)."""

    def to_internal_value(self, data: Any) -> bool:
        if not isinstance(data, bool):
            self.fail("invalid", input=data)
        return data


class StrictIntegerField(serializers.IntegerField):
    """IntegerField that rejects JSON booleans (True/False)."""

    def to_internal_value(self, data: Any) -> int:
        if isinstance(data, bool):
            self.fail("invalid")
        return super().to_internal_value(data)


class AiUsageSerializer(serializers.Serializer):
    used_today = serializers.IntegerField(min_value=0)
    daily_limit = serializers.IntegerField(min_value=0)
    remaining = serializers.IntegerField(min_value=0)
    unlimited = serializers.BooleanField(
        required=False,
        help_text=(
            "하루 질문 수와 전체 예산 때문에 거절되지 않는 사용자(관리자)인지. "
            "true면 `remaining`은 줄지 않으며 화면에 쓰지 않는다."
        ),
    )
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


class TaChatRequestSerializer(serializers.Serializer):
    experiment_slug = serializers.CharField(
        required=False,
        allow_null=True,
        default=None,
        max_length=160,
        help_text="현재 실험 slug (단말기 T2에서 실험 밖 질문 시 null 또는 생략)",
    )
    conversation_id = serializers.UUIDField(
        required=False,
        allow_null=True,
        default=None,
        help_text="이어갈 대화 ID (새 대화 시작 시 null 또는 생략)",
    )
    message = serializers.CharField(
        allow_blank=False,
        trim_whitespace=False,
        help_text="사용자 질문 내용 (1~2,000자, NUL 문자 금지)",
    )
    hint_level = StrictIntegerField(
        min_value=1,
        max_value=3,
        help_text="요청 힌트 단계 (1: 되묻기, 2: 개념 힌트, 3: 정답과 설명)",
    )
    simulator_state = serializers.JSONField(
        required=False,
        allow_null=True,
        default=None,
        help_text="현재 화면의 시뮬레이터 상태 (11-experiment-types.md 형식, type 필수, 4KB 이내)",
    )

    def validate_experiment_slug(self, value: str | None) -> str | None:
        if value is None:
            return None
        if not SLUG_RE.fullmatch(value):
            raise serializers.ValidationError("experiment_slug는 소문자 slug 형식이어야 해요.")
        return value

    def validate_message(self, value: str) -> str:
        if "\x00" in value:
            raise serializers.ValidationError("질문에 NUL 문자를 포함할 수 없어요.")
        stripped = value.strip()
        if not stripped:
            raise serializers.ValidationError("질문 내용을 입력해 주세요.")
        if len(value) > MAX_QUESTION_CHARS:
            raise serializers.ValidationError(
                f"질문은 최대 {MAX_QUESTION_CHARS}자까지 입력할 수 있어요."
            )
        return value

    def validate_simulator_state(self, value: Any) -> dict[str, Any] | None:
        if value is None:
            return None
        if not isinstance(value, dict):
            raise serializers.ValidationError("simulator_state는 JSON 객체여야 해요.")
        state_type = value.get("type")
        if not isinstance(state_type, str) or state_type not in ExperimentTypeKey.values:
            raise serializers.ValidationError(
                "simulator_state.type은 유효한 실험 타입 키여야 해요."
            )
        try:
            serialized = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError) as exc:
            raise serializers.ValidationError(
                "simulator_state를 JSON으로 직렬화할 수 없어요."
            ) from exc
        if "\x00" in serialized or "\\u0000" in serialized:
            raise serializers.ValidationError("simulator_state에 NUL 문자를 포함할 수 없어요.")
        if len(serialized.encode("utf-8")) > MAX_SIMULATOR_STATE_BYTES:
            raise serializers.ValidationError("simulator_state는 4KB 이내여야 해요.")
        return value


class TaMessageItemSerializer(serializers.ModelSerializer[Message]):
    role = serializers.CharField(read_only=True, help_text="user | assistant")
    cache_hit = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ("id", "role", "content", "hint_level", "cache_hit", "created_at")

    def get_cache_hit(self, obj: Message) -> bool | None:
        if obj.role == MessageRole.USER:
            return None
        return bool(obj.cache_hit)


class TaConversationSerializer(serializers.Serializer):
    conversation_id = serializers.UUIDField()
    experiment_slug = serializers.CharField(allow_null=True)
    messages = TaMessageItemSerializer(many=True)

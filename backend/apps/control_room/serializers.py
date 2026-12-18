from __future__ import annotations

from typing import Any

from drf_spectacular.extensions import OpenApiSerializerFieldExtension
from drf_spectacular.plumbing import ResolvedComponent
from rest_framework import serializers

CONTROL_ROOM_SOURCE_CHOICES = ("prometheus", "redis_only")


class ControlRoomSourceField(serializers.ChoiceField):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(choices=CONTROL_ROOM_SOURCE_CHOICES, **kwargs)


class ControlRoomSourceFieldExtension(OpenApiSerializerFieldExtension):
    target_class = ControlRoomSourceField

    def map_serializer_field(self, auto_schema: Any, direction: str) -> dict[str, Any]:
        component = ResolvedComponent(
            name="ControlRoomSourceEnum",
            type=ResolvedComponent.SCHEMA,
            object="ControlRoomSourceEnum",
            schema={
                "type": "string",
                "enum": list(CONTROL_ROOM_SOURCE_CHOICES),
                "description": "\n".join(
                    f"* `{choice}` - {choice}" for choice in CONTROL_ROOM_SOURCE_CHOICES
                ),
            },
        )
        auto_schema.registry.register_on_missing(component)
        return component.ref


class ServersSerializer(serializers.Serializer):
    asgi = serializers.IntegerField(
        allow_null=True, help_text="최근 약 10~20초 안에 API 요청을 처리한 서버 프로세스 수"
    )
    celery_workers = serializers.IntegerField(allow_null=True)


class TrafficSerializer(serializers.Serializer):
    window_sec = serializers.IntegerField()
    requests = serializers.IntegerField(allow_null=True)
    rps = serializers.FloatField(allow_null=True)
    p95_ms = serializers.IntegerField(
        allow_null=True,
        help_text=(
            "히스토그램 구간 상한값(ms). 10000ms 초과 구간(le:inf)에 걸리면 "
            "하한값 10000을 반환하며 요청이 없으면 null"
        ),
    )
    error_rate = serializers.FloatField(allow_null=True)


class RealtimeSerializer(serializers.Serializer):
    campus_online = serializers.IntegerField(allow_null=True)
    golden_bell_online = serializers.IntegerField(allow_null=True)


class CacheStatsSerializer(serializers.Serializer):
    enabled = serializers.BooleanField(allow_null=True)
    disabled_until = serializers.DateTimeField(allow_null=True)
    hit_rate = serializers.FloatField(allow_null=True)
    toggle_available = serializers.BooleanField()


class AiStatsSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(choices=["mock", "live"])
    tokens_today = serializers.IntegerField(allow_null=True)
    budget_tokens = serializers.IntegerField(allow_null=True)


class QueuesSerializer(serializers.Serializer):
    pending = serializers.IntegerField()
    dlq = serializers.DictField(child=serializers.IntegerField())
    dlq_total = serializers.IntegerField()


class GoldenBellStatsSerializer(serializers.Serializer):
    live_event_id = serializers.IntegerField(allow_null=True)
    online = serializers.IntegerField(allow_null=True)
    answers_per_sec = serializers.IntegerField(allow_null=True)
    servers = serializers.IntegerField(allow_null=True)


class ControlRoomMetricsSerializer(serializers.Serializer):
    generated_at = serializers.DateTimeField()
    source = ControlRoomSourceField()
    servers = ServersSerializer()
    traffic = TrafficSerializer()
    realtime = RealtimeSerializer()
    cache = CacheStatsSerializer()
    ai = AiStatsSerializer()
    queues = QueuesSerializer(allow_null=True)
    golden_bell = GoldenBellStatsSerializer()


class CacheToggleRequestSerializer(serializers.Serializer):
    cache_enabled = serializers.BooleanField()
    duration_sec = serializers.IntegerField(min_value=10, max_value=120, default=30)

    def to_internal_value(self, data):  # type: ignore[no-untyped-def]
        # Strict boolean: DRF BooleanField would otherwise accept "false", 0, "off", ...
        if isinstance(data, dict) and "cache_enabled" in data:
            if not isinstance(data["cache_enabled"], bool):
                raise serializers.ValidationError(
                    {"cache_enabled": ["true 또는 false만 보낼 수 있어요."]}
                )
        if isinstance(data, dict) and isinstance(data.get("duration_sec"), bool):
            raise serializers.ValidationError({"duration_sec": ["정수를 보내 주세요."]})
        return super().to_internal_value(data)


class CacheToggleStateSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    disabled_until = serializers.DateTimeField(allow_null=True)
    changed_at = serializers.DateTimeField()

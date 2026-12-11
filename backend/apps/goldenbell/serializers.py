from __future__ import annotations

from rest_framework import serializers

from apps.goldenbell.models import GbEventStatus, GbQuestionKind
from apps.goldenbell.redis_lua import Role

# --- Request serializers --------------------------------------------------------------------


class GbJoinRequestSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(choices=[Role.PLAYER, Role.HOST], default=Role.PLAYER)


class GbCreateEventRequestSerializer(serializers.Serializer):
    title = serializers.CharField(min_length=1, max_length=100)
    scheduled_at = serializers.DateTimeField()
    time_limit_sec = serializers.IntegerField(min_value=5, max_value=60, default=15)
    question_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        min_length=1,
        max_length=30,
    )

    def validate_scheduled_at(self, value):
        if value.tzinfo is None:
            raise serializers.ValidationError("시간대 정보(UTC ISO 8601)가 포함되어야 해요.")
        return value


# --- Response serializers -------------------------------------------------------------------


class GbEventSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    scheduled_at = serializers.DateTimeField()
    status = serializers.ChoiceField(choices=GbEventStatus.values)
    question_count = serializers.IntegerField()
    time_limit_sec = serializers.IntegerField()
    participant_count = serializers.IntegerField()
    join_url = serializers.URLField()


class GbEventListSerializer(serializers.Serializer):
    events = GbEventSerializer(many=True)


class GbParticipantSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nickname = serializers.CharField()
    alive = serializers.BooleanField()
    is_guest = serializers.BooleanField()


class GbJoinResultSerializer(serializers.Serializer):
    ticket = serializers.CharField()
    expires_at = serializers.DateTimeField()
    ws_path = serializers.CharField()
    role = serializers.ChoiceField(choices=[Role.PLAYER, Role.HOST])
    participant = GbParticipantSerializer(allow_null=True)
    event = GbEventSerializer()


class GbRankingItemSerializer(serializers.Serializer):
    rank = serializers.IntegerField()
    participant_id = serializers.IntegerField()
    nickname = serializers.CharField()
    score = serializers.IntegerField()
    total_latency_ms = serializers.IntegerField()
    is_guest = serializers.BooleanField()


class GbMyResultSerializer(serializers.Serializer):
    participant_id = serializers.IntegerField()
    rank = serializers.IntegerField()
    score = serializers.IntegerField()
    total_latency_ms = serializers.IntegerField()
    eliminated_at_seq = serializers.IntegerField(allow_null=True)


class GbResultsSerializer(serializers.Serializer):
    event_id = serializers.IntegerField()
    question_count = serializers.IntegerField()
    participant_count = serializers.IntegerField()
    rankings = GbRankingItemSerializer(many=True)
    me = GbMyResultSerializer(allow_null=True)


class GbLiveStateSerializer(serializers.Serializer):
    event_id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=GbEventStatus.values)
    phase = serializers.CharField(allow_null=True)
    seq = serializers.IntegerField()
    question_count = serializers.IntegerField()
    deadline_at = serializers.DateTimeField(allow_null=True)
    answer_grace_ms = serializers.IntegerField()
    alive = serializers.IntegerField()
    participant_count = serializers.IntegerField()


class GbAdminQuestionSerializer(serializers.Serializer):
    seq = serializers.IntegerField()
    question_id = serializers.IntegerField(allow_null=True)
    experiment_slug = serializers.CharField()
    building_slug = serializers.CharField()
    kind = serializers.ChoiceField(choices=GbQuestionKind.values)
    body = serializers.CharField()
    choices = serializers.ListField(child=serializers.CharField())
    answer = serializers.IntegerField()
    explanation = serializers.CharField()


class GbPoolQuestionSerializer(serializers.Serializer):
    question_id = serializers.IntegerField(allow_null=True)
    experiment_slug = serializers.CharField()
    experiment_title = serializers.CharField()
    building_slug = serializers.CharField()
    kind = serializers.ChoiceField(choices=GbQuestionKind.values)
    body = serializers.CharField()
    choices = serializers.ListField(child=serializers.CharField())
    answer = serializers.IntegerField()
    explanation = serializers.CharField()


class GbPoolListSerializer(serializers.Serializer):
    questions = GbPoolQuestionSerializer(many=True)


class GbAdminEventSerializer(GbEventSerializer):
    questions = GbAdminQuestionSerializer(many=True)
    live = GbLiveStateSerializer()

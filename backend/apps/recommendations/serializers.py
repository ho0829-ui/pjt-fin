from __future__ import annotations

import re
from typing import Any

from rest_framework import serializers

from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.recommendations.models import InterestGoal, InterestLevel, RecommendationContext

MAX_PREFERRED_BUILDINGS = 4
MAX_PREFERRED_BUILDINGS_RAW = 20
DEFAULT_RECOMMENDATION_LIMIT = 6
MIN_RECOMMENDATION_LIMIT = 1
MAX_RECOMMENDATION_LIMIT = 10
_POSITIVE_INT_RE = re.compile(r"^[1-9]\d*$")


class InterestProfileUpdateSerializer(serializers.Serializer):
    preferred_buildings = serializers.ListField(
        child=serializers.CharField(max_length=64),
        allow_empty=True,
        max_length=MAX_PREFERRED_BUILDINGS_RAW,
    )
    goal = serializers.ChoiceField(choices=InterestGoal.choices)
    level = serializers.ChoiceField(choices=InterestLevel.choices)

    def validate_preferred_buildings(self, value: list[str]) -> list[str]:
        deduped: list[str] = []
        seen: set[str] = set()
        for raw in value:
            slug = raw.strip()
            if not slug:
                raise serializers.ValidationError("연구동 slug는 비어 있을 수 없어요.")
            if slug not in seen:
                seen.add(slug)
                deduped.append(slug)

        if len(deduped) > MAX_PREFERRED_BUILDINGS:
            raise serializers.ValidationError(
                f"선호 연구동은 최대 {MAX_PREFERRED_BUILDINGS}개까지 선택할 수 있어요."
            )

        if not deduped:
            return []

        open_lab_slugs = set(
            Building.objects.filter(
                slug__in=deduped,
                kind=BuildingKind.LAB,
                status=BuildingStatus.OPEN,
            ).values_list("slug", flat=True)
        )
        invalid = [slug for slug in deduped if slug not in open_lab_slugs]
        if invalid:
            raise serializers.ValidationError(
                f"운영 중인 연구동만 선택할 수 있어요: {', '.join(invalid)}"
            )
        return deduped


class InterestProfileResponseSerializer(serializers.Serializer):
    preferred_buildings = serializers.ListField(child=serializers.CharField())
    goal = serializers.ChoiceField(choices=InterestGoal.choices)
    level = serializers.ChoiceField(choices=InterestLevel.choices)
    updated_at = serializers.DateTimeField()


class RecommendationQuerySerializer(serializers.Serializer):
    context = serializers.ChoiceField(choices=RecommendationContext.choices)
    experiment = serializers.CharField(required=False, allow_blank=True, max_length=160)
    post = serializers.CharField(required=False, allow_blank=True, max_length=32)
    limit = serializers.CharField(required=False, allow_blank=True, max_length=16)

    def validate_limit(self, value: str) -> int:
        stripped = value.strip()
        if not stripped or not _POSITIVE_INT_RE.match(stripped):
            raise serializers.ValidationError(
                f"limit은 {MIN_RECOMMENDATION_LIMIT}~{MAX_RECOMMENDATION_LIMIT} 사이 정수여야 해요."
            )
        parsed = int(stripped)
        if not (MIN_RECOMMENDATION_LIMIT <= parsed <= MAX_RECOMMENDATION_LIMIT):
            raise serializers.ValidationError(
                f"limit은 {MIN_RECOMMENDATION_LIMIT}~{MAX_RECOMMENDATION_LIMIT} 사이 정수여야 해요."
            )
        return parsed

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        context = attrs["context"]
        raw_exp = (attrs.get("experiment") or "").strip()
        raw_post = (attrs.get("post") or "").strip()

        if "limit" not in attrs:
            attrs["limit"] = DEFAULT_RECOMMENDATION_LIMIT

        if context == RecommendationContext.RESULT:
            if not raw_exp:
                raise serializers.ValidationError(
                    {"experiment": ["context=result일 때는 experiment가 필요해요."]}
                )
            attrs["experiment_slug"] = raw_exp
        else:
            attrs["experiment_slug"] = None

        if context == RecommendationContext.POST:
            if not raw_post or not _POSITIVE_INT_RE.match(raw_post):
                raise serializers.ValidationError(
                    {"post": ["context=post일 때는 양의 정수 post ID가 필요해요."]}
                )
            attrs["post_id"] = int(raw_post)
        else:
            attrs["post_id"] = None

        return attrs


class RecommendedExperimentSerializer(serializers.Serializer):
    slug = serializers.CharField()
    title = serializers.CharField()
    building_slug = serializers.CharField()
    type_key = serializers.CharField()
    difficulty = serializers.IntegerField()
    is_flagship = serializers.BooleanField()


class RecommendationItemSerializer(serializers.Serializer):
    log_id = serializers.IntegerField()
    rank = serializers.IntegerField()
    reason = serializers.CharField()
    experiment = RecommendedExperimentSerializer()


class RecommendationListResponseSerializer(serializers.Serializer):
    recommendations = RecommendationItemSerializer(many=True)


class RecommendationClickResponseSerializer(serializers.Serializer):
    log_id = serializers.IntegerField()
    clicked_at = serializers.DateTimeField()

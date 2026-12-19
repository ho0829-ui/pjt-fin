from __future__ import annotations

from rest_framework import serializers

from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.recommendations.models import InterestGoal, InterestLevel

MAX_PREFERRED_BUILDINGS = 4


class InterestProfileUpdateSerializer(serializers.Serializer):
    preferred_buildings = serializers.ListField(
        child=serializers.CharField(max_length=64),
        allow_empty=True,
        max_length=MAX_PREFERRED_BUILDINGS,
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

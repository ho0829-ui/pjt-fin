from __future__ import annotations

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.campus.models import Building
from apps.labs.models import Concept, Experiment


class BuildingConceptSummarySerializer(serializers.ModelSerializer[Concept]):
    class Meta:
        model = Concept
        fields = ("id", "slug", "name")


class BuildingExperimentItemSerializer(serializers.ModelSerializer[Experiment]):
    type_key = serializers.CharField(source="type_id", read_only=True)
    concepts = serializers.SerializerMethodField()

    class Meta:
        model = Experiment
        fields = (
            "id",
            "slug",
            "title",
            "type_key",
            "is_flagship",
            "difficulty",
            "sort_order",
            "concepts",
        )

    @extend_schema_field(BuildingConceptSummarySerializer(many=True))
    def get_concepts(self, obj: Experiment) -> list[dict[str, object]]:
        links = getattr(obj, "prefetched_experiment_concepts", None)
        if links is None:
            links = obj.experiment_concepts.select_related("concept").order_by("concept__slug")
        concepts = [link.concept for link in links]
        return BuildingConceptSummarySerializer(concepts, many=True).data


class BuildingDetailSerializer(serializers.ModelSerializer[Building]):
    kind = serializers.CharField(read_only=True, help_text="lab | facility")
    status = serializers.CharField(read_only=True, help_text="open | construction | planned")
    experiments = BuildingExperimentItemSerializer(
        source="published_experiments",
        many=True,
        read_only=True,
    )

    class Meta:
        model = Building
        fields = (
            "id",
            "slug",
            "kind",
            "name",
            "status",
            "map_slot",
            "theme",
            "module_key",
            "color",
            "sort_order",
            "experiments",
        )


class CampusMapBuildingSerializer(serializers.ModelSerializer[Building]):
    kind = serializers.CharField(read_only=True, help_text="lab | facility")
    status = serializers.CharField(read_only=True, help_text="open | construction | planned")

    class Meta:
        model = Building
        fields = (
            "id",
            "slug",
            "kind",
            "name",
            "status",
            "map_slot",
            "theme",
            "module_key",
            "color",
            "sort_order",
        )


class CampusMapResponseSerializer(serializers.Serializer):
    buildings = CampusMapBuildingSerializer(many=True, read_only=True)

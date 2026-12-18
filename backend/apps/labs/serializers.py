from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.labs.models import Concept, ConceptSource, Experiment, Video


class LabConceptSummarySerializer(serializers.ModelSerializer[Concept]):
    class Meta:
        model = Concept
        fields = ("id", "slug", "name")


class LabConceptRefSerializer(serializers.ModelSerializer[Concept]):
    building_slug = serializers.SerializerMethodField()

    class Meta:
        model = Concept
        fields = ("id", "slug", "name", "building_slug")

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_building_slug(self, obj: Concept) -> str | None:
        return obj.building.slug if obj.building_id is not None and obj.building else None


class ExperimentSourceItemSerializer(serializers.Serializer[dict[str, Any]]):
    title = serializers.CharField()
    url = serializers.CharField()
    license = serializers.CharField(required=False, allow_blank=True)


class ExperimentMisconceptionPublicSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.CharField()
    text = serializers.CharField()


class ExperimentDetailSerializer(serializers.ModelSerializer[Experiment]):
    building_slug = serializers.CharField(source="building.slug", read_only=True)
    building_name = serializers.CharField(source="building.name", read_only=True)
    type_key = serializers.CharField(source="type_id", read_only=True)
    sources = serializers.SerializerMethodField()
    misconceptions = serializers.SerializerMethodField()
    concepts = serializers.SerializerMethodField()

    class Meta:
        model = Experiment
        fields = (
            "id",
            "slug",
            "building_slug",
            "building_name",
            "type_key",
            "title",
            "is_flagship",
            "difficulty",
            "sort_order",
            "config",
            "content",
            "sources",
            "misconceptions",
            "concepts",
        )

    @extend_schema_field(ExperimentSourceItemSerializer(many=True))
    def get_sources(self, obj: Experiment) -> list[dict[str, Any]]:
        if not isinstance(obj.sources, list):
            return []
        out: list[dict[str, Any]] = []
        for item in obj.sources:
            if isinstance(item, dict):
                entry: dict[str, Any] = {
                    "title": str(item.get("title", "")),
                    "url": str(item.get("url", "")),
                }
                if "license" in item:
                    entry["license"] = str(item.get("license", ""))
                out.append(entry)
        return out

    @extend_schema_field(ExperimentMisconceptionPublicSerializer(many=True))
    def get_misconceptions(self, obj: Experiment) -> list[dict[str, str]]:
        """Expose only id and text; advisor simulator config stays internal."""
        if not isinstance(obj.misconceptions, list):
            return []
        return [
            {
                "id": str(item["id"]),
                "text": str(item["text"]),
            }
            for item in obj.misconceptions
            if isinstance(item, dict) and "id" in item and "text" in item
        ]

    @extend_schema_field(LabConceptSummarySerializer(many=True))
    def get_concepts(self, obj: Experiment) -> list[dict[str, Any]]:
        links = getattr(obj, "prefetched_experiment_concepts", None)
        if links is None:
            links = obj.experiment_concepts.select_related("concept").order_by("concept__slug")
        return LabConceptSummarySerializer([link.concept for link in links], many=True).data


class ConceptGraphItemSerializer(serializers.ModelSerializer[Concept]):
    building_slug = serializers.SerializerMethodField()
    prerequisite_slugs = serializers.SerializerMethodField()

    class Meta:
        model = Concept
        fields = (
            "id",
            "slug",
            "name",
            "building_slug",
            "origin",
            "prerequisite_slugs",
        )

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_building_slug(self, obj: Concept) -> str | None:
        return obj.building.slug if obj.building_id is not None and obj.building else None

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_prerequisite_slugs(self, obj: Concept) -> list[str]:
        links = getattr(obj, "prefetched_prerequisite_links", None)
        if links is None:
            links = obj.prerequisite_links.select_related("prerequisite").order_by(
                "prerequisite__slug"
            )
        return [link.prerequisite.slug for link in links]


class ConceptListResponseSerializer(serializers.Serializer[dict[str, Any]]):
    concepts = ConceptGraphItemSerializer(many=True)


class ConceptSourceItemSerializer(serializers.ModelSerializer[ConceptSource]):
    class Meta:
        model = ConceptSource
        fields = ("source_url", "license", "language", "fetched_at")


class ConceptExperimentSummarySerializer(serializers.ModelSerializer[Experiment]):
    type_key = serializers.CharField(source="type_id", read_only=True)
    building_slug = serializers.CharField(source="building.slug", read_only=True)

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
            "building_slug",
        )


class ConceptDetailSerializer(serializers.ModelSerializer[Concept]):
    building_slug = serializers.SerializerMethodField()
    sources = ConceptSourceItemSerializer(many=True, read_only=True)
    prerequisites = serializers.SerializerMethodField()
    next_concepts = serializers.SerializerMethodField()
    experiments = serializers.SerializerMethodField()

    class Meta:
        model = Concept
        fields = (
            "id",
            "slug",
            "name",
            "summary",
            "building_slug",
            "origin",
            "sources",
            "prerequisites",
            "next_concepts",
            "experiments",
        )

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_building_slug(self, obj: Concept) -> str | None:
        return obj.building.slug if obj.building_id is not None and obj.building else None

    @extend_schema_field(LabConceptRefSerializer(many=True))
    def get_prerequisites(self, obj: Concept) -> list[dict[str, Any]]:
        links = getattr(obj, "prefetched_prerequisite_links", None)
        if links is None:
            links = obj.prerequisite_links.select_related("prerequisite__building").order_by(
                "prerequisite__slug"
            )
        return LabConceptRefSerializer([link.prerequisite for link in links], many=True).data

    @extend_schema_field(LabConceptRefSerializer(many=True))
    def get_next_concepts(self, obj: Concept) -> list[dict[str, Any]]:
        links = getattr(obj, "prefetched_dependent_links", None)
        if links is None:
            links = obj.dependent_links.select_related("concept__building").order_by(
                "concept__slug"
            )
        return LabConceptRefSerializer([link.concept for link in links], many=True).data

    @extend_schema_field(ConceptExperimentSummarySerializer(many=True))
    def get_experiments(self, obj: Concept) -> list[dict[str, Any]]:
        links = getattr(obj, "prefetched_published_exp_links", None)
        if links is None:
            links = obj.experiment_concepts.select_related("experiment__building").filter(
                experiment__status="published"
            )
        experiments = sorted(
            (link.experiment for link in links),
            key=lambda exp: (exp.sort_order, exp.slug),
        )
        return ConceptExperimentSummarySerializer(experiments, many=True).data


class ConceptVideoItemSerializer(serializers.ModelSerializer[Video]):
    class Meta:
        model = Video
        fields = ("youtube_id", "title", "channel", "published_at")


class ConceptVideoListResponseSerializer(serializers.Serializer[dict[str, Any]]):
    videos = ConceptVideoItemSerializer(many=True)

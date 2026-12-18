from __future__ import annotations

from django.contrib import admin

from apps.labs.models import (
    Concept,
    ConceptPrerequisite,
    ConceptSource,
    Experiment,
    ExperimentConcept,
    ExperimentType,
    Video,
)


@admin.register(Concept)
class ConceptAdmin(admin.ModelAdmin):
    list_display = ("id", "slug", "name", "building", "origin", "updated_at")
    list_filter = ("origin", "building")
    search_fields = ("slug", "name")
    ordering = ("slug",)


@admin.register(ConceptPrerequisite)
class ConceptPrerequisiteAdmin(admin.ModelAdmin):
    list_display = ("id", "concept", "prerequisite", "created_at")
    raw_id_fields = ("concept", "prerequisite")
    ordering = ("concept__slug", "prerequisite__slug")


@admin.register(ConceptSource)
class ConceptSourceAdmin(admin.ModelAdmin):
    list_display = ("id", "concept", "language", "license", "source_url", "fetched_at")
    list_filter = ("language", "license")
    search_fields = ("concept__slug", "source_url")
    raw_id_fields = ("concept",)
    ordering = ("concept__slug", "source_url")


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    list_display = ("id", "concept", "youtube_id", "title", "channel", "published_at")
    search_fields = ("concept__slug", "youtube_id", "title", "channel")
    raw_id_fields = ("concept",)
    ordering = ("concept__slug", "youtube_id")


@admin.register(ExperimentType)
class ExperimentTypeAdmin(admin.ModelAdmin):
    list_display = ("key", "name", "version", "updated_at")
    search_fields = ("key", "name")
    ordering = ("key",)


@admin.register(Experiment)
class ExperimentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "slug",
        "title",
        "building",
        "type",
        "status",
        "is_flagship",
        "difficulty",
        "sort_order",
    )
    list_filter = ("status", "building", "type", "is_flagship", "difficulty")
    search_fields = ("slug", "title")
    raw_id_fields = ("building", "type")
    ordering = ("sort_order", "slug")


@admin.register(ExperimentConcept)
class ExperimentConceptAdmin(admin.ModelAdmin):
    list_display = ("id", "experiment", "concept", "created_at")
    raw_id_fields = ("experiment", "concept")
    ordering = ("experiment__slug", "concept__slug")

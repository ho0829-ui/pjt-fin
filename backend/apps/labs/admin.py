from __future__ import annotations

from typing import Any

from django.contrib import admin
from django.db import transaction

from apps.common.cache import invalidate as invalidate_public_cache
from apps.labs.models import (
    Concept,
    ConceptPrerequisite,
    ConceptSource,
    Experiment,
    ExperimentConcept,
    ExperimentType,
    Video,
)


class PublicCacheInvalidatingAdminMixin:
    """Invalidate the shared public GET response cache on commit after admin mutations."""

    def save_model(self, request: Any, obj: Any, form: Any, change: bool) -> None:
        super().save_model(request, obj, form, change)  # type: ignore[misc]
        transaction.on_commit(invalidate_public_cache)

    def delete_model(self, request: Any, obj: Any) -> None:
        super().delete_model(request, obj)  # type: ignore[misc]
        transaction.on_commit(invalidate_public_cache)

    def delete_queryset(self, request: Any, queryset: Any) -> None:
        super().delete_queryset(request, queryset)  # type: ignore[misc]
        transaction.on_commit(invalidate_public_cache)

    def save_related(self, request: Any, form: Any, formsets: Any, change: bool) -> None:
        super().save_related(request, form, formsets, change)  # type: ignore[misc]
        transaction.on_commit(invalidate_public_cache)


@admin.register(Concept)
class ConceptAdmin(PublicCacheInvalidatingAdminMixin, admin.ModelAdmin):
    list_display = ("id", "slug", "name", "building", "origin", "updated_at")
    list_filter = ("origin", "building")
    search_fields = ("slug", "name")
    ordering = ("slug",)


@admin.register(ConceptPrerequisite)
class ConceptPrerequisiteAdmin(PublicCacheInvalidatingAdminMixin, admin.ModelAdmin):
    list_display = ("id", "concept", "prerequisite", "created_at")
    raw_id_fields = ("concept", "prerequisite")
    ordering = ("concept__slug", "prerequisite__slug")


@admin.register(ConceptSource)
class ConceptSourceAdmin(PublicCacheInvalidatingAdminMixin, admin.ModelAdmin):
    list_display = ("id", "concept", "language", "license", "source_url", "fetched_at")
    list_filter = ("language", "license")
    search_fields = ("concept__slug", "source_url")
    raw_id_fields = ("concept",)
    ordering = ("concept__slug", "source_url")


@admin.register(Video)
class VideoAdmin(PublicCacheInvalidatingAdminMixin, admin.ModelAdmin):
    list_display = ("id", "concept", "youtube_id", "title", "channel", "published_at")
    search_fields = ("concept__slug", "youtube_id", "title", "channel")
    raw_id_fields = ("concept",)
    ordering = ("concept__slug", "youtube_id")


@admin.register(ExperimentType)
class ExperimentTypeAdmin(PublicCacheInvalidatingAdminMixin, admin.ModelAdmin):
    list_display = ("key", "name", "version", "updated_at")
    search_fields = ("key", "name")
    ordering = ("key",)


@admin.register(Experiment)
class ExperimentAdmin(PublicCacheInvalidatingAdminMixin, admin.ModelAdmin):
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
class ExperimentConceptAdmin(PublicCacheInvalidatingAdminMixin, admin.ModelAdmin):
    list_display = ("id", "experiment", "concept", "created_at")
    raw_id_fields = ("experiment", "concept")
    ordering = ("experiment__slug", "concept__slug")

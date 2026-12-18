from __future__ import annotations

from django.contrib import admin

from apps.labs.models import Concept, ConceptPrerequisite, ConceptSource, Video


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

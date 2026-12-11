from __future__ import annotations

from django.contrib import admin

from apps.goldenbell.models import GbAnswer, GbEvent, GbParticipant, GbQuestion


@admin.register(GbEvent)
class GbEventAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "status", "scheduled_at", "finalized_at", "created_at")
    list_filter = ("status",)
    search_fields = ("title",)
    ordering = ("-id",)


@admin.register(GbQuestion)
class GbQuestionAdmin(admin.ModelAdmin):
    list_display = ("id", "event", "seq", "kind", "question_id", "building_slug", "answer")
    list_filter = ("kind", "building_slug")
    ordering = ("event_id", "seq")


@admin.register(GbParticipant)
class GbParticipantAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "event",
        "user",
        "guest_id",
        "guest_nickname",
        "final_rank",
        "final_score",
        "eliminated_at_seq",
    )
    list_filter = ("event",)
    ordering = ("event_id", "final_rank", "id")


@admin.register(GbAnswer)
class GbAnswerAdmin(admin.ModelAdmin):
    list_display = ("id", "participant", "seq", "is_correct", "latency_ms", "received_at")
    list_filter = ("is_correct",)
    ordering = ("participant_id", "seq")

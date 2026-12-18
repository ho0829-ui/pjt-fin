from __future__ import annotations

from django.contrib import admin

from apps.labs.admin import PublicCacheInvalidatingAdminMixin
from apps.quizzes.models import ExperimentProgress, Question, QuestionConcept, QuizAttempt


@admin.register(Question)
class QuestionAdmin(PublicCacheInvalidatingAdminMixin, admin.ModelAdmin):
    list_display = (
        "id",
        "experiment",
        "key",
        "kind",
        "source",
        "verified",
        "golden_bell_ok",
        "updated_at",
    )
    list_filter = ("kind", "source", "verified", "golden_bell_ok")
    search_fields = ("experiment__slug", "key", "body")
    raw_id_fields = ("experiment",)
    ordering = ("experiment__slug", "key")


@admin.register(QuestionConcept)
class QuestionConceptAdmin(PublicCacheInvalidatingAdminMixin, admin.ModelAdmin):
    list_display = ("id", "question", "concept", "created_at")
    raw_id_fields = ("question", "concept")
    ordering = ("question_id", "concept__slug")


@admin.register(ExperimentProgress)
class ExperimentProgressAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "experiment",
        "status",
        "best_score",
        "attempts",
        "last_visited_at",
    )
    list_filter = ("status",)
    raw_id_fields = ("user", "experiment")
    ordering = ("-last_visited_at", "-id")


@admin.register(QuizAttempt)
class QuizAttemptAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "question",
        "context",
        "is_correct",
        "hint_level",
        "elapsed_ms",
        "created_at",
    )
    list_filter = ("context", "is_correct", "hint_level")
    list_select_related = ("user", "question__experiment")
    raw_id_fields = ("user", "question")
    ordering = ("-created_at", "-id")

from django.contrib import admin

from apps.advisor.models import AgentRun, Assignment, ReviewSchedule


@admin.register(AgentRun)
class AgentRunAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "trigger", "status", "reason", "tokens", "created_at")
    list_filter = ("trigger", "status")
    search_fields = ("user__email", "user__nickname", "reason")
    raw_id_fields = ("user",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "experiment",
        "kind",
        "misconception_id",
        "status",
        "due_at",
        "created_at",
    )
    list_filter = ("kind", "status")
    search_fields = ("user__email", "user__nickname", "experiment__slug", "misconception_id")
    raw_id_fields = ("user", "experiment", "agent_run")
    readonly_fields = ("created_at", "updated_at")


@admin.register(ReviewSchedule)
class ReviewScheduleAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "concept",
        "next_review_at",
        "interval_days",
        "ease",
        "streak",
        "updated_at",
    )
    search_fields = ("user__email", "user__nickname", "concept__slug", "concept__name")
    raw_id_fields = ("user", "concept")
    readonly_fields = ("created_at", "updated_at")

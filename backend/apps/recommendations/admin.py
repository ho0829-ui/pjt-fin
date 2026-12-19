from __future__ import annotations

from django.contrib import admin

from apps.recommendations.models import InterestProfile, ItemSimilarity, RecommendationLog


@admin.register(InterestProfile)
class InterestProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "goal", "level", "updated_at")
    list_filter = ("goal", "level")
    raw_id_fields = ("user",)


@admin.register(ItemSimilarity)
class ItemSimilarityAdmin(admin.ModelAdmin):
    list_display = ("source_experiment", "target_experiment", "score", "computed_at")
    raw_id_fields = ("source_experiment", "target_experiment")


@admin.register(RecommendationLog)
class RecommendationLogAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "experiment",
        "context",
        "rank",
        "score",
        "clicked_at",
        "created_at",
    )
    list_filter = ("context",)
    raw_id_fields = ("user", "experiment", "source_experiment")

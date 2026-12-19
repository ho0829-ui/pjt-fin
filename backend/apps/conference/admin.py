from __future__ import annotations

from django.contrib import admin

from apps.conference.models import Follow, Submission, SubmissionLike


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "type", "user", "status", "like_count", "post", "created_at")
    list_filter = ("status", "type")
    search_fields = ("title", "abstract", "user__nickname")
    raw_id_fields = ("user", "post")
    readonly_fields = ("created_at", "updated_at")


@admin.register(SubmissionLike)
class SubmissionLikeAdmin(admin.ModelAdmin):
    list_display = ("id", "submission", "user", "created_at")
    raw_id_fields = ("submission", "user")
    readonly_fields = ("created_at", "updated_at")


@admin.register(Follow)
class FollowAdmin(admin.ModelAdmin):
    list_display = ("id", "follower", "following", "created_at")
    raw_id_fields = ("follower", "following")
    readonly_fields = ("created_at", "updated_at")

from django.contrib import admin

from apps.lounge.models import Comment, Post, PostLike


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("id", "category", "title", "user", "like_count", "comment_count", "deleted_at")
    list_filter = ("category",)
    search_fields = ("title",)
    raw_id_fields = ("user", "accepted_comment")


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("id", "post", "parent", "user", "deleted_at")
    raw_id_fields = ("post", "parent", "user")


@admin.register(PostLike)
class PostLikeAdmin(admin.ModelAdmin):
    list_display = ("id", "post", "user", "created_at")
    raw_id_fields = ("post", "user")

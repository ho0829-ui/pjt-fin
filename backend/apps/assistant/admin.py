from django.contrib import admin

from apps.assistant.models import Conversation, Message, RagChunk, SemanticCache


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "experiment", "created_at")
    search_fields = ("id", "user__nickname")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("id", "conversation", "role", "hint_level", "cache_hit", "created_at")
    list_filter = ("role", "hint_level", "cache_hit")
    readonly_fields = ("created_at", "updated_at")


@admin.register(RagChunk)
class RagChunkAdmin(admin.ModelAdmin):
    list_display = ("id", "experiment", "concept", "heading", "embed_model", "created_at")
    list_filter = ("embed_model",)
    search_fields = ("heading", "content_hash")
    readonly_fields = ("created_at", "updated_at")


@admin.register(SemanticCache)
class SemanticCacheAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "experiment",
        "hint_level",
        "embed_model",
        "hit_count",
        "expires_at",
        "created_at",
    )
    list_filter = ("hint_level", "embed_model")
    readonly_fields = ("created_at", "updated_at")

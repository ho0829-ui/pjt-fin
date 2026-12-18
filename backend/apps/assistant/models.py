from __future__ import annotations

import uuid

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import Q
from pgvector.django import HnswIndex, VectorField

from apps.common.models import TimeStampedModel

EMBEDDING_DIMENSIONS = 1536


class MessageRole(models.TextChoices):
    USER = "user", "User"
    ASSISTANT = "assistant", "Assistant"


class Conversation(TimeStampedModel):
    """AI TA conversation scoped to one user and optionally one experiment (03-database.md §7)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ta_conversations",
    )
    experiment = models.ForeignKey(
        "labs.Experiment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ta_conversations",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"], name="asst_conv_user_created_idx"),
        ]

    def __str__(self) -> str:
        return f"conv={self.pk} user={self.user_id}"


class Message(TimeStampedModel):
    """Single user or assistant turn within a TA conversation (03-database.md §7)."""

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ta_messages",
    )
    experiment = models.ForeignKey(
        "labs.Experiment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ta_messages",
    )
    role = models.CharField(max_length=16, choices=MessageRole.choices)
    content = models.TextField()
    hint_level = models.PositiveSmallIntegerField()
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    cache_hit = models.BooleanField(default=False)
    latency_ms = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(hint_level__gte=1, hint_level__lte=3),
                name="asst_msg_hint_level_range",
            ),
        ]
        indexes = [
            models.Index(fields=["conversation", "created_at"], name="asst_msg_conv_created_idx"),
        ]

    def __str__(self) -> str:
        return f"msg={self.pk} conv={self.conversation_id} role={self.role}"


class RagChunk(TimeStampedModel):
    """Embedded content chunk for TA RAG (published experiments) and library search (D33, D57)."""

    experiment = models.ForeignKey(
        "labs.Experiment",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="rag_chunks",
    )
    concept = models.ForeignKey(
        "labs.Concept",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="rag_chunks",
    )
    heading = models.CharField(max_length=255)
    content = models.TextField()
    embedding = VectorField(dimensions=EMBEDDING_DIMENSIONS)
    embed_model = models.CharField(max_length=100)
    source_url = models.URLField(max_length=500, null=True, blank=True)
    license = models.CharField(max_length=100, null=True, blank=True)
    content_hash = models.CharField(max_length=64)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(experiment__isnull=False, concept__isnull=False),
                name="asst_rag_not_both_exp_and_concept",
            ),
        ]
        indexes = [
            HnswIndex(
                name="asst_rag_embedding_hnsw_idx",
                fields=["embedding"],
                opclasses=["vector_cosine_ops"],
            ),
            GinIndex(
                name="asst_rag_content_trgm_idx",
                fields=["content"],
                opclasses=["gin_trgm_ops"],
            ),
            models.Index(fields=["experiment"], name="asst_rag_experiment_idx"),
            models.Index(fields=["concept"], name="asst_rag_concept_idx"),
            models.Index(fields=["embed_model"], name="asst_rag_embed_model_idx"),
        ]

    def __str__(self) -> str:
        owner = f"exp={self.experiment_id}" if self.experiment_id else f"concept={self.concept_id}"
        return f"chunk={self.pk} {owner} ({self.heading})"


class SemanticCache(TimeStampedModel):
    """Per-experiment, per-hint-level semantic answer cache with 7-day TTL (06-ai.md §4)."""

    experiment = models.ForeignKey(
        "labs.Experiment",
        on_delete=models.CASCADE,
        related_name="semantic_caches",
    )
    hint_level = models.PositiveSmallIntegerField()
    question = models.TextField()
    question_embedding = VectorField(dimensions=EMBEDDING_DIMENSIONS)
    answer = models.TextField()
    sources = models.JSONField(default=list)
    embed_model = models.CharField(max_length=100)
    hit_count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(hint_level__gte=1, hint_level__lte=3),
                name="asst_semcache_hint_level_range",
            ),
        ]
        indexes = [
            HnswIndex(
                name="asst_semcache_emb_hnsw_idx",
                fields=["question_embedding"],
                opclasses=["vector_cosine_ops"],
            ),
            models.Index(
                fields=["experiment", "hint_level"],
                name="asst_semcache_exp_hint_idx",
            ),
            models.Index(fields=["expires_at"], name="asst_semcache_expires_idx"),
        ]

    def __str__(self) -> str:
        return f"semcache={self.pk} exp={self.experiment_id} hint={self.hint_level}"

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q


class GbEventStatus(models.TextChoices):
    SCHEDULED = "scheduled", "Scheduled"
    LIVE = "live", "Live"
    ENDED = "ended", "Ended"


class GbQuestionKind(models.TextChoices):
    CHOICE = "choice", "Choice"
    PREDICT = "predict", "Predict"
    OX = "ox", "OX"


class GbEvent(models.Model):
    """Golden Bell live quiz event (03-database.md §9, D51)."""

    title = models.CharField(max_length=100)
    scheduled_at = models.DateTimeField()
    status = models.CharField(
        max_length=20,
        choices=GbEventStatus.choices,
        default=GbEventStatus.SCHEDULED,
    )
    settings = models.JSONField(default=dict)
    finalized_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "gb_events"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["status"],
                condition=Q(status=GbEventStatus.LIVE),
                name="gb_events_single_live_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "scheduled_at"], name="gb_events_status_sched_idx"),
        ]

    @property
    def time_limit_sec(self) -> int:
        raw = (self.settings or {}).get("time_limit_sec", 15)
        return int(raw) if isinstance(raw, int) else 15

    def __str__(self) -> str:
        return f"[{self.status}] {self.title} (#{self.pk})"


class GbQuestion(models.Model):
    """Snapshot of a Golden Bell question at event creation time (D59).

    question_id is a nullable BigIntegerField until B's quizzes.Question model lands,
    at which point a follow-up migration converts it to ForeignKey(on_delete=SET_NULL).
    """

    event = models.ForeignKey(GbEvent, on_delete=models.CASCADE, related_name="questions")
    seq = models.PositiveSmallIntegerField()
    question_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    experiment_slug = models.CharField(max_length=120, blank=True, default="")
    building_slug = models.CharField(max_length=120, blank=True, default="")
    kind = models.CharField(max_length=20, choices=GbQuestionKind.choices)
    body = models.TextField()
    choices = models.JSONField(default=list)
    answer = models.PositiveSmallIntegerField()
    explanation = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "gb_questions"
        ordering = ["event_id", "seq"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "seq"],
                name="gb_questions_event_seq_uniq",
            ),
        ]

    def __str__(self) -> str:
        return f"Event #{self.event_id} Q{self.seq}"


class GbParticipant(models.Model):
    """Registered user or guest participant in a Golden Bell event."""

    event = models.ForeignKey(GbEvent, on_delete=models.CASCADE, related_name="participants")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="gb_participants",
    )
    guest_id = models.UUIDField(null=True, blank=True)
    guest_nickname = models.CharField(max_length=40, null=True, blank=True)
    final_score = models.IntegerField(default=0)
    total_latency_ms = models.BigIntegerField(default=0)
    final_rank = models.IntegerField(null=True, blank=True)
    eliminated_at_seq = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "gb_participants"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    (Q(user__isnull=False) & Q(guest_id__isnull=True))
                    | (Q(user__isnull=True) & Q(guest_id__isnull=False))
                ),
                name="gb_participants_user_xor_guest",
            ),
            models.UniqueConstraint(
                fields=["event", "user"],
                condition=Q(user__isnull=False),
                name="gb_participants_event_user_uniq",
            ),
            models.UniqueConstraint(
                fields=["event", "guest_id"],
                condition=Q(guest_id__isnull=False),
                name="gb_participants_event_guest_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["event", "final_rank", "total_latency_ms", "id"],
                name="gb_participants_rank_idx",
            ),
        ]

    @property
    def is_guest(self) -> bool:
        return self.guest_id is not None

    @property
    def display_nickname(self) -> str:
        if self.guest_id is not None:
            return self.guest_nickname or "게스트"
        if self.user is not None:
            return self.user.nickname
        return "탈퇴한 연구원"

    def __str__(self) -> str:
        return f"Event #{self.event_id} Participant #{self.pk}"


class GbAnswer(models.Model):
    """Persisted Golden Bell answer bulk-inserted during finalize_event (D51)."""

    participant = models.ForeignKey(
        GbParticipant,
        on_delete=models.CASCADE,
        related_name="answers",
    )
    seq = models.PositiveSmallIntegerField()
    answer_id = models.UUIDField()
    answer = models.JSONField()
    is_correct = models.BooleanField()
    latency_ms = models.IntegerField()
    received_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "gb_answers"
        ordering = ["participant_id", "seq"]
        constraints = [
            models.UniqueConstraint(
                fields=["participant", "seq"],
                name="gb_answers_participant_seq_uniq",
            ),
        ]

    def __str__(self) -> str:
        return f"Participant #{self.participant_id} Q{self.seq}"

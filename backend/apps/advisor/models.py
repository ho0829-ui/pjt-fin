from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import TimeStampedModel


class AgentRunTrigger(models.TextChoices):
    ATTEMPT = "attempt", "Attempt"
    GOLDEN_BELL = "golden_bell", "Golden Bell"
    SCHEDULE = "schedule", "Schedule"


class AgentRunStatus(models.TextChoices):
    COMPLETED = "completed", "Completed"
    SKIPPED = "skipped", "Skipped"
    FAILED = "failed", "Failed"


class AssignmentKind(models.TextChoices):
    MISCONCEPTION_LAB = "misconception_lab", "Misconception Lab"
    REVIEW = "review", "Review"


class AssignmentStatus(models.TextChoices):
    ASSIGNED = "assigned", "Assigned"
    DONE = "done", "Done"
    EXPIRED = "expired", "Expired"


class AgentRun(TimeStampedModel):
    """Execution trace of a single advisor agent run (03-database.md §8, 06-ai.md §2)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="agent_runs",
    )
    trigger = models.CharField(
        max_length=20,
        choices=AgentRunTrigger.choices,
        default=AgentRunTrigger.ATTEMPT,
    )
    steps = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=20,
        choices=AgentRunStatus.choices,
    )
    reason = models.CharField(max_length=64, blank=True, default="")
    tokens = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["user", "-created_at"],
                name="advisor_run_user_created_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"run={self.pk} user={self.user_id} {self.trigger}:{self.status}"


class Assignment(TimeStampedModel):
    """Misconception reproduction or review assignment issued by the advisor (03-database.md §8)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="advisor_assignments",
    )
    experiment = models.ForeignKey(
        "labs.Experiment",
        on_delete=models.PROTECT,
        related_name="advisor_assignments",
    )
    kind = models.CharField(
        max_length=32,
        choices=AssignmentKind.choices,
        default=AssignmentKind.MISCONCEPTION_LAB,
    )
    simulator_config = models.JSONField(default=dict)
    misconception_id = models.CharField(max_length=100, null=True, blank=True)
    misconception = models.TextField(null=True, blank=True)
    reason = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=AssignmentStatus.choices,
        default=AssignmentStatus.ASSIGNED,
    )
    due_at = models.DateTimeField(null=True, blank=True)
    agent_run = models.ForeignKey(
        AgentRun,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assignments",
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "experiment", "misconception_id"],
                condition=Q(status=AssignmentStatus.ASSIGNED, misconception_id__isnull=False),
                name="advisor_assign_active_misc_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "status", "-created_at"],
                name="advisor_assign_user_st_crt_idx",
            ),
            models.Index(
                fields=["status", "due_at"],
                name="advisor_assign_st_due_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"assignment={self.pk} user={self.user_id} exp={self.experiment_id} ({self.status})"


class ReviewSchedule(TimeStampedModel):
    """Per-user SM-2 spaced repetition review schedule for a concept (03-database.md §8)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="review_schedules",
    )
    concept = models.ForeignKey(
        "labs.Concept",
        on_delete=models.CASCADE,
        related_name="review_schedules",
    )
    next_review_at = models.DateTimeField()
    interval_days = models.PositiveIntegerField(default=1)
    ease = models.FloatField(default=2.5)
    streak = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["next_review_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "concept"],
                name="advisor_review_user_concept_uniq",
            ),
            models.CheckConstraint(
                condition=Q(interval_days__gte=1),
                name="advisor_review_interval_gte_1",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "next_review_at"],
                name="advisor_review_user_next_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"review user={self.user_id} concept={self.concept_id} next={self.next_review_at}"

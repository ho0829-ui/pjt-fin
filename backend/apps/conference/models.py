from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.common.models import TimeStampedModel

SUBMISSION_TITLE_MAX_LENGTH = 100
SUBMISSION_ABSTRACT_MAX_LENGTH = 2_000
REVIEW_NOTE_MAX_LENGTH = 1_000
CONFIG_MAX_BYTES = 4_096
GALLERY_ABSTRACT_EXCERPT_LENGTH = 120

ALLOWED_SUBMISSION_TYPE_KEYS = frozenset(
    {
        "cpu_scheduler",
        "url_journey",
        "db_index",
        "hash_table",
    }
)


class SubmissionStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    REVIEWING = "reviewing", "Reviewing"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"


class Submission(TimeStampedModel):
    """User-submitted simulator experiment config for the conference gallery (03-database §11)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conference_submissions",
    )
    title = models.CharField(max_length=SUBMISSION_TITLE_MAX_LENGTH)
    abstract = models.TextField()
    type = models.ForeignKey(
        "labs.ExperimentType",
        on_delete=models.PROTECT,
        db_column="type_key",
        related_name="conference_submissions",
    )
    config = models.JSONField(default=dict)
    status = models.CharField(
        max_length=20,
        choices=SubmissionStatus.choices,
        default=SubmissionStatus.REVIEWING,
    )
    review_note = models.TextField(blank=True, default="")
    post = models.ForeignKey(
        "lounge.Post",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    like_count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "conference_submissions"
        indexes = [
            models.Index(
                fields=["status", "-created_at"],
                name="conf_sub_status_created_idx",
            ),
            models.Index(
                fields=["user", "-created_at"],
                name="conf_sub_user_created_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=SubmissionStatus.values),
                name="conf_sub_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"Submission({self.pk}, {self.type_id}, {self.status})"


class SubmissionLike(TimeStampedModel):
    """Per-user like on an accepted conference submission (03-database §11)."""

    submission = models.ForeignKey(
        Submission,
        on_delete=models.CASCADE,
        related_name="likes",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="submission_likes",
    )

    class Meta:
        db_table = "submission_likes"
        constraints = [
            models.UniqueConstraint(
                fields=["submission", "user"],
                name="conf_sub_like_sub_user_uniq",
            ),
        ]

    def __str__(self) -> str:
        return f"SubmissionLike(submission={self.submission_id}, user={self.user_id})"


class Follow(TimeStampedModel):
    """Directed researcher follow edge (03-database §11, D53)."""

    follower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="following_links",
    )
    following = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="follower_links",
    )

    class Meta:
        db_table = "follows"
        indexes = [
            models.Index(
                fields=["follower", "-created_at"],
                name="follows_follower_created_idx",
            ),
            models.Index(
                fields=["following", "-created_at"],
                name="follows_following_created_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["follower", "following"],
                name="follows_follower_following_uniq",
            ),
            models.CheckConstraint(
                condition=~Q(follower=F("following")),
                name="follows_no_self",
            ),
        ]

    def __str__(self) -> str:
        return f"Follow({self.follower_id} -> {self.following_id})"

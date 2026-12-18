from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import TimeStampedModel

POST_TITLE_MAX_LENGTH = 100
POST_BODY_MAX_LENGTH = 10_000
COMMENT_BODY_MAX_LENGTH = 2_000


class PostCategory(models.TextChoices):
    QUESTION = "question", "질문"
    FREE = "free", "자유"
    CONFERENCE = "conference", "학회"


class Post(TimeStampedModel):
    """Lounge post (03-database §10). Soft-deleted via ``deleted_at``."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="lounge_posts",
    )
    category = models.CharField(max_length=20, choices=PostCategory.choices)
    title = models.CharField(max_length=POST_TITLE_MAX_LENGTH)
    body = models.TextField()
    simulator_state = models.JSONField(null=True, blank=True)
    accepted_comment = models.ForeignKey(
        "lounge.Comment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    view_count = models.PositiveIntegerField(default=0)
    like_count = models.PositiveIntegerField(default=0)
    comment_count = models.PositiveIntegerField(default=0)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "posts"
        indexes = [
            models.Index(
                fields=["category", "-id"],
                name="posts_live_category_idx",
                condition=Q(deleted_at__isnull=True),
            ),
            models.Index(
                fields=["user", "-id"],
                name="posts_live_user_idx",
                condition=Q(deleted_at__isnull=True),
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(category__in=PostCategory.values),
                name="posts_category_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"Post({self.pk}, {self.category})"


class Comment(TimeStampedModel):
    """Comment or one-level reply (``parent``) on a post. Soft-deleted via ``deleted_at``."""

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="lounge_comments",
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="replies",
    )
    body = models.TextField()
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "comments"
        indexes = [models.Index(fields=["post", "id"], name="comments_post_id_idx")]

    def __str__(self) -> str:
        return f"Comment({self.pk}, post={self.post_id})"


class PostLike(TimeStampedModel):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="lounge_post_likes",
    )

    class Meta:
        db_table = "post_likes"
        constraints = [
            models.UniqueConstraint(fields=["post", "user"], name="post_likes_post_user_uniq"),
        ]

    def __str__(self) -> str:
        return f"PostLike(post={self.post_id}, user={self.user_id})"

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.common.models import TimeStampedModel


class InterestGoal(models.TextChoices):
    INTERVIEW = "interview", "면접 대비"
    FUNDAMENTALS = "fundamentals", "CS 기초 다지기"
    PROJECT = "project", "프로젝트 실전"


class InterestLevel(models.TextChoices):
    BEGINNER = "beginner", "입문"
    INTERMEDIATE = "intermediate", "중급"
    ADVANCED = "advanced", "심화"


class RecommendationContext(models.TextChoices):
    RESULT = "result", "실험 결과"
    HOME = "home", "단말기 홈"
    POST = "post", "라운지 글"


class InterestProfile(TimeStampedModel):
    """T7 관심사 문답 결과 및 서버 계산 가중치 보정 (03-database.md §6, D53 OneToOne PK 예외)."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="interest_profile",
    )
    preferred_buildings = models.JSONField(default=list, blank=True)
    goal = models.CharField(max_length=20, choices=InterestGoal.choices)
    level = models.CharField(max_length=20, choices=InterestLevel.choices)
    weights = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "interest_profiles"
        constraints = [
            models.CheckConstraint(
                condition=Q(goal__in=InterestGoal.values),
                name="rec_interest_goal_valid",
            ),
            models.CheckConstraint(
                condition=Q(level__in=InterestLevel.values),
                name="rec_interest_level_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"InterestProfile(user={self.user_id}, goal={self.goal}, level={self.level})"


class ItemSimilarity(TimeStampedModel):
    """아이템 기반 협업 필터링 코사인 유사도 행렬 (03-database.md §6)."""

    source_experiment = models.ForeignKey(
        "labs.Experiment",
        on_delete=models.CASCADE,
        related_name="similar_targets",
    )
    target_experiment = models.ForeignKey(
        "labs.Experiment",
        on_delete=models.CASCADE,
        related_name="similar_sources",
    )
    score = models.FloatField()
    computed_at = models.DateTimeField()

    class Meta:
        db_table = "item_similarities"
        ordering = ["source_experiment_id", "-score", "target_experiment_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_experiment", "target_experiment"],
                name="rec_item_sim_src_tgt_uniq",
            ),
            models.CheckConstraint(
                condition=~Q(source_experiment=F("target_experiment")),
                name="rec_item_sim_no_self",
            ),
            models.CheckConstraint(
                condition=Q(score__gte=0.0, score__lte=1.0),
                name="rec_item_sim_score_range",
            ),
        ]
        indexes = [
            models.Index(
                fields=["source_experiment", "-score"],
                name="rec_item_sim_src_score_idx",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"ItemSimilarity({self.source_experiment_id}->{self.target_experiment_id}: "
            f"{self.score:.3f})"
        )


class RecommendationLog(TimeStampedModel):
    """추천 노출 및 클릭 기록 (03-database.md §6)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="recommendation_logs",
    )
    experiment = models.ForeignKey(
        "labs.Experiment",
        on_delete=models.CASCADE,
        related_name="recommendation_logs",
    )
    context = models.CharField(max_length=20, choices=RecommendationContext.choices)
    source_experiment = models.ForeignKey(
        "labs.Experiment",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="source_recommendation_logs",
    )
    rank = models.PositiveSmallIntegerField()
    score = models.FloatField()
    reason = models.TextField()
    signals = models.JSONField(default=dict, blank=True)
    clicked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "recommendation_logs"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(context__in=RecommendationContext.values),
                name="rec_log_context_valid",
            ),
            models.CheckConstraint(
                condition=Q(rank__gte=1),
                name="rec_log_rank_positive",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "-created_at"],
                name="rec_log_user_created_idx",
            ),
            models.Index(
                fields=["context", "-created_at"],
                name="rec_log_ctx_created_idx",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"RecommendationLog(id={self.pk}, user={self.user_id}, "
            f"exp={self.experiment_id}, rank={self.rank})"
        )

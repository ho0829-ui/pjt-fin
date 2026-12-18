from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import TimeStampedModel


class QuestionKind(models.TextChoices):
    PREDICT = "predict", "Predict"
    CHOICE = "choice", "Choice"
    OX = "ox", "OX"


class QuestionSource(models.TextChoices):
    CONTENT = "content", "Content"
    AI_GENERATED = "ai_generated", "AI Generated"


class QuestionManager(models.Manager["Question"]):
    def get_by_natural_key(self, experiment_slug: str, key: str) -> Question:
        return self.get(experiment__slug=experiment_slug, key=key)


class Question(TimeStampedModel):
    """Quiz question attached to an experiment (03-database.md §4, D40)."""

    experiment = models.ForeignKey(
        "labs.Experiment",
        on_delete=models.PROTECT,
        related_name="questions",
    )
    key = models.CharField(max_length=100)
    kind = models.CharField(max_length=20, choices=QuestionKind.choices)
    body = models.TextField()
    choices = models.JSONField(null=True, blank=True)
    answer = models.JSONField()
    hints = models.JSONField(default=list, blank=True)
    explanation = models.TextField(blank=True, default="")
    misconception = models.CharField(max_length=100, null=True, blank=True)
    source = models.CharField(
        max_length=20,
        choices=QuestionSource.choices,
        default=QuestionSource.CONTENT,
    )
    verified = models.BooleanField(default=False)
    golden_bell_ok = models.BooleanField(default=False)

    objects = QuestionManager()

    class Meta:
        ordering = ["experiment__slug", "key"]
        constraints = [
            models.UniqueConstraint(
                fields=["experiment", "key"],
                name="quizzes_question_exp_key_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["experiment", "source", "verified"],
                name="quizzes_q_exp_src_ver_idx",
            ),
        ]

    def natural_key(self) -> tuple[str, str]:
        return (self.experiment.slug, self.key)

    natural_key.dependencies = ["labs.experiment"]

    def __str__(self) -> str:
        return f"{self.experiment.slug}:{self.key}"


class QuestionConceptManager(models.Manager["QuestionConcept"]):
    def get_by_natural_key(
        self, experiment_slug: str, question_key: str, concept_slug: str
    ) -> QuestionConcept:
        return self.get(
            question__experiment__slug=experiment_slug,
            question__key=question_key,
            concept__slug=concept_slug,
        )


class QuestionConcept(TimeStampedModel):
    """Many-to-many join between Question and Concept (03-database.md §4)."""

    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="question_concepts",
    )
    concept = models.ForeignKey(
        "labs.Concept",
        on_delete=models.CASCADE,
        related_name="question_concepts",
    )

    objects = QuestionConceptManager()

    class Meta:
        ordering = ["question_id", "concept__slug"]
        constraints = [
            models.UniqueConstraint(
                fields=["question", "concept"],
                name="quizzes_question_concept_uniq",
            ),
        ]

    def natural_key(self) -> tuple[str, str, str]:
        return (self.question.experiment.slug, self.question.key, self.concept.slug)

    natural_key.dependencies = ["quizzes.question", "labs.concept"]

    def __str__(self) -> str:
        return f"{self.question_id} <-> {self.concept.slug}"


class ProgressStatus(models.TextChoices):
    NOT_STARTED = "not_started", "Not Started"
    IN_PROGRESS = "in_progress", "In Progress"
    COMPLETED = "completed", "Completed"


class ExperimentProgress(TimeStampedModel):
    """Per-user experiment progress and resumable simulator state (03-database.md §5)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="experiment_progresses",
    )
    experiment = models.ForeignKey(
        "labs.Experiment",
        on_delete=models.PROTECT,
        related_name="user_progresses",
    )
    status = models.CharField(
        max_length=20,
        choices=ProgressStatus.choices,
        default=ProgressStatus.NOT_STARTED,
    )
    best_score = models.PositiveSmallIntegerField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    last_state = models.JSONField(null=True, blank=True)
    last_visited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_visited_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "experiment"],
                name="quizzes_exp_prog_user_exp_uniq",
            ),
            models.CheckConstraint(
                condition=Q(best_score__isnull=True) | Q(best_score__gte=0, best_score__lte=100),
                name="quizzes_exp_prog_score_range",
            ),
        ]

    def __str__(self) -> str:
        return f"user={self.user_id} exp={self.experiment_id} ({self.status})"


class AttemptContext(models.TextChoices):
    EXPERIMENT = "experiment", "Experiment"
    REVIEW = "review", "Review"
    ADVISOR = "advisor", "Advisor"


class QuizAttempt(TimeStampedModel):
    """Per-user quiz submission record (03-database.md §5, D37, D40)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quiz_attempts",
    )
    question = models.ForeignKey(
        Question,
        on_delete=models.PROTECT,
        related_name="attempts",
    )
    context = models.CharField(
        max_length=20,
        choices=AttemptContext.choices,
        default=AttemptContext.EXPERIMENT,
    )
    answer = models.JSONField()
    is_correct = models.BooleanField()
    hint_level = models.PositiveSmallIntegerField(default=0)
    elapsed_ms = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(hint_level__gte=0, hint_level__lte=3),
                name="quizzes_attempt_hint_range",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "-created_at"],
                name="quizzes_att_user_created_idx",
            ),
            models.Index(
                fields=["question", "is_correct"],
                name="quizzes_att_q_correct_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"attempt={self.pk} user={self.user_id} q={self.question_id}"

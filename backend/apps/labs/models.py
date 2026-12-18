from __future__ import annotations

from django.db import models
from django.db.models import F, Q

from apps.common.models import TimeStampedModel


class ConceptOrigin(models.TextChoices):
    CONTENT = "content", "Content"
    COLLECTED = "collected", "Collected"


class SourceLanguage(models.TextChoices):
    KO = "ko", "Korean"
    EN = "en", "English"


class ConceptManager(models.Manager["Concept"]):
    def get_by_natural_key(self, slug: str) -> Concept:
        return self.get(slug=slug)


class Concept(TimeStampedModel):
    """CS concept node in the curriculum/prerequisite graph (03-database.md §3, D53)."""

    slug = models.SlugField(max_length=160, unique=True)
    name = models.CharField(max_length=200)
    summary = models.TextField(blank=True, default="")
    building = models.ForeignKey(
        "campus.Building",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="concepts",
    )
    origin = models.CharField(
        max_length=20,
        choices=ConceptOrigin.choices,
        default=ConceptOrigin.CONTENT,
    )

    objects = ConceptManager()

    class Meta:
        ordering = ["slug"]
        indexes = [
            models.Index(fields=["origin"], name="labs_concept_origin_idx"),
        ]

    def natural_key(self) -> tuple[str]:
        return (self.slug,)

    natural_key.dependencies = ["campus.building"]

    def __str__(self) -> str:
        return f"{self.name} ({self.slug})"


class ConceptPrerequisiteManager(models.Manager["ConceptPrerequisite"]):
    def get_by_natural_key(self, concept_slug: str, prerequisite_slug: str) -> ConceptPrerequisite:
        return self.get(concept__slug=concept_slug, prerequisite__slug=prerequisite_slug)


class ConceptPrerequisite(TimeStampedModel):
    """Directed prerequisite edge: `prerequisite` precedes `concept` (DAG)."""

    concept = models.ForeignKey(
        Concept,
        on_delete=models.CASCADE,
        related_name="prerequisite_links",
    )
    prerequisite = models.ForeignKey(
        Concept,
        on_delete=models.CASCADE,
        related_name="dependent_links",
    )

    objects = ConceptPrerequisiteManager()

    class Meta:
        ordering = ["concept__slug", "prerequisite__slug"]
        constraints = [
            models.UniqueConstraint(
                fields=["concept", "prerequisite"],
                name="labs_concept_prereq_uniq",
            ),
            models.CheckConstraint(
                condition=~Q(concept=F("prerequisite")),
                name="labs_concept_prereq_no_self",
            ),
        ]

    def natural_key(self) -> tuple[str, str]:
        return (self.concept.slug, self.prerequisite.slug)

    natural_key.dependencies = ["labs.concept"]

    def __str__(self) -> str:
        return f"{self.prerequisite.slug} -> {self.concept.slug}"


class ConceptSourceManager(models.Manager["ConceptSource"]):
    def get_by_natural_key(self, concept_slug: str, source_url: str) -> ConceptSource:
        return self.get(concept__slug=concept_slug, source_url=source_url)


class ConceptSource(TimeStampedModel):
    """External attribution and license record for a collected concept (NF1303)."""

    concept = models.ForeignKey(
        Concept,
        on_delete=models.CASCADE,
        related_name="sources",
    )
    source_url = models.URLField(max_length=500)
    license = models.CharField(max_length=100)
    language = models.CharField(
        max_length=10,
        choices=SourceLanguage.choices,
        default=SourceLanguage.KO,
    )
    fetched_at = models.DateTimeField()

    objects = ConceptSourceManager()

    class Meta:
        ordering = ["concept__slug", "source_url"]
        constraints = [
            models.UniqueConstraint(
                fields=["concept", "source_url"],
                name="labs_concept_source_uniq",
            ),
        ]

    def natural_key(self) -> tuple[str, str]:
        return (self.concept.slug, self.source_url)

    natural_key.dependencies = ["labs.concept"]

    def __str__(self) -> str:
        return f"{self.concept.slug} ({self.language}, {self.license})"


class VideoManager(models.Manager["Video"]):
    def get_by_natural_key(self, concept_slug: str, youtube_id: str) -> Video:
        return self.get(concept__slug=concept_slug, youtube_id=youtube_id)


class Video(TimeStampedModel):
    """YouTube lecture video metadata linked to a concept (D57, metadata only)."""

    concept = models.ForeignKey(
        Concept,
        on_delete=models.CASCADE,
        related_name="videos",
    )
    youtube_id = models.CharField(max_length=32)
    title = models.CharField(max_length=300)
    channel = models.CharField(max_length=200)
    published_at = models.DateTimeField(null=True, blank=True)
    fetched_at = models.DateTimeField()

    objects = VideoManager()

    class Meta:
        ordering = ["concept__slug", "youtube_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["concept", "youtube_id"],
                name="labs_video_concept_youtube_uniq",
            ),
        ]

    def natural_key(self) -> tuple[str, str]:
        return (self.concept.slug, self.youtube_id)

    natural_key.dependencies = ["labs.concept"]

    def __str__(self) -> str:
        return f"{self.concept.slug}: {self.youtube_id}"


class ExperimentTypeKey(models.TextChoices):
    CPU_SCHEDULER = "cpu_scheduler", "CPU Scheduler"
    URL_JOURNEY = "url_journey", "URL Journey"
    DB_INDEX = "db_index", "DB Index"
    HASH_TABLE = "hash_table", "Hash Table"
    CACHE_TOGGLE = "cache_toggle", "Cache Toggle"
    PANEL = "panel", "Panel"


class ExperimentTypeManager(models.Manager["ExperimentType"]):
    def get_by_natural_key(self, key: str) -> ExperimentType:
        return self.get(key=key)


class ExperimentType(TimeStampedModel):
    """Simulator or panel experiment type schema (03-database.md §2, D53)."""

    key = models.CharField(
        max_length=50,
        primary_key=True,
        choices=ExperimentTypeKey.choices,
    )
    name = models.CharField(max_length=100)
    config_schema = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)

    objects = ExperimentTypeManager()

    class Meta:
        ordering = ["key"]

    def natural_key(self) -> tuple[str]:
        return (self.key,)

    def __str__(self) -> str:
        return f"{self.name} ({self.key})"


class ExperimentStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"


class ExperimentManager(models.Manager["Experiment"]):
    def get_by_natural_key(self, slug: str) -> Experiment:
        return self.get(slug=slug)


class Experiment(TimeStampedModel):
    """Experiment instance (simulator type + default config + content) (03-database.md §2)."""

    slug = models.SlugField(max_length=160, unique=True)
    building = models.ForeignKey(
        "campus.Building",
        on_delete=models.PROTECT,
        related_name="experiments",
    )
    type = models.ForeignKey(
        ExperimentType,
        on_delete=models.PROTECT,
        db_column="type_key",
        related_name="experiments",
    )
    title = models.CharField(max_length=200)
    config = models.JSONField(default=dict)
    misconceptions = models.JSONField(default=list, blank=True)
    is_flagship = models.BooleanField(default=False)
    difficulty = models.PositiveSmallIntegerField(default=1)
    content = models.TextField(blank=True, default="")
    sources = models.JSONField(default=list, blank=True)
    content_path = models.CharField(max_length=255, blank=True, default="")
    content_hash = models.CharField(max_length=64, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=ExperimentStatus.choices,
        default=ExperimentStatus.DRAFT,
    )
    sort_order = models.PositiveSmallIntegerField(default=100)

    objects = ExperimentManager()

    class Meta:
        ordering = ["sort_order", "slug"]
        constraints = [
            models.CheckConstraint(
                condition=Q(difficulty__gte=1, difficulty__lte=3),
                name="labs_experiment_difficulty_range",
            ),
        ]
        indexes = [
            models.Index(
                fields=["building", "status", "sort_order"],
                name="labs_exp_bldg_status_sort_idx",
            ),
        ]

    def natural_key(self) -> tuple[str]:
        return (self.slug,)

    natural_key.dependencies = ["campus.building", "labs.experimenttype"]

    def __str__(self) -> str:
        return f"{self.title} ({self.slug})"


class ExperimentConceptManager(models.Manager["ExperimentConcept"]):
    def get_by_natural_key(self, experiment_slug: str, concept_slug: str) -> ExperimentConcept:
        return self.get(experiment__slug=experiment_slug, concept__slug=concept_slug)


class ExperimentConcept(TimeStampedModel):
    """Many-to-many join between Experiment and Concept (03-database.md §3)."""

    experiment = models.ForeignKey(
        Experiment,
        on_delete=models.CASCADE,
        related_name="experiment_concepts",
    )
    concept = models.ForeignKey(
        Concept,
        on_delete=models.CASCADE,
        related_name="experiment_concepts",
    )

    objects = ExperimentConceptManager()

    class Meta:
        ordering = ["experiment__slug", "concept__slug"]
        constraints = [
            models.UniqueConstraint(
                fields=["experiment", "concept"],
                name="labs_experiment_concept_uniq",
            ),
        ]

    def natural_key(self) -> tuple[str, str]:
        return (self.experiment.slug, self.concept.slug)

    natural_key.dependencies = ["labs.experiment", "labs.concept"]

    def __str__(self) -> str:
        return f"{self.experiment.slug} <-> {self.concept.slug}"

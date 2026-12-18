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

from __future__ import annotations

from django.db import models

from apps.common.models import TimeStampedModel


class BuildingKind(models.TextChoices):
    LAB = "lab", "Lab"
    FACILITY = "facility", "Facility"


class BuildingStatus(models.TextChoices):
    OPEN = "open", "Open"
    CONSTRUCTION = "construction", "Construction"
    PLANNED = "planned", "Planned"


class BuildingManager(models.Manager["Building"]):
    def get_by_natural_key(self, slug: str) -> Building:
        return self.get(slug=slug)


class Building(TimeStampedModel):
    """Campus lab or facility building (03-database.md §2, D53)."""

    slug = models.SlugField(max_length=64, unique=True)
    kind = models.CharField(max_length=20, choices=BuildingKind.choices)
    name = models.CharField(max_length=100)
    status = models.CharField(
        max_length=20,
        choices=BuildingStatus.choices,
        default=BuildingStatus.OPEN,
    )
    map_slot = models.CharField(max_length=50)
    theme = models.CharField(max_length=50, null=True, blank=True)
    module_key = models.CharField(max_length=50, null=True, blank=True)
    color = models.CharField(max_length=20)
    sort_order = models.PositiveSmallIntegerField(default=100)

    objects = BuildingManager()

    class Meta:
        ordering = ["sort_order", "slug"]

    def natural_key(self) -> tuple[str]:
        return (self.slug,)

    def __str__(self) -> str:
        return f"{self.name} ({self.slug})"

from __future__ import annotations

from django.db import models


class TimeStampedModel(models.Model):
    """Abstract base model providing UTC created_at and updated_at timestamps (03-database §0)."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

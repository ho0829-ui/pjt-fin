"""Tests for common abstract models (TimeStampedModel, D62)."""

from __future__ import annotations

from django.apps import apps as django_apps
from django.db import models

from apps.common.models import TimeStampedModel


def test_timestamped_model_is_abstract_with_utc_timestamp_fields() -> None:
    assert TimeStampedModel._meta.abstract is True
    assert TimeStampedModel not in django_apps.get_models()

    field_map = {f.name: f for f in TimeStampedModel._meta.local_fields}
    assert set(field_map.keys()) == {"created_at", "updated_at"}

    created_at = field_map["created_at"]
    updated_at = field_map["updated_at"]
    assert isinstance(created_at, models.DateTimeField)
    assert isinstance(updated_at, models.DateTimeField)
    assert created_at.auto_now_add is True
    assert updated_at.auto_now is True

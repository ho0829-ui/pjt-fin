from __future__ import annotations

import importlib
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured

from config.settings.base import _normalize_database_url


def test_prod_settings_requires_secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_SECRET_KEY", "")
    monkeypatch.setenv("DATABASE_URL", "postgres://app:app@localhost:5432/campus_v2")
    sys.modules.pop("config.settings.prod", None)

    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        importlib.import_module("config.settings.prod")

    sys.modules.pop("config.settings.prod", None)


def test_normalize_database_url_converts_asyncpg_scheme() -> None:
    assert (
        _normalize_database_url("postgresql+asyncpg://app:app@localhost:5432/campus_v2")
        == "postgres://app:app@localhost:5432/campus_v2"
    )
    assert (
        _normalize_database_url("postgres://app:app@localhost:5432/campus_v2")
        == "postgres://app:app@localhost:5432/campus_v2"
    )

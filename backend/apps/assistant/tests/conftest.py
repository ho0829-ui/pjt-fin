from __future__ import annotations

from collections.abc import Iterator

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.common.redis import delete_by_prefix


@pytest.fixture(autouse=True)
def _clean_assistant_redis_keys() -> Iterator[None]:
    """Delete only keys under this test session's Redis prefix before and after each test."""
    prefix = settings.REDIS_KEY_PREFIX
    assert prefix.startswith("test:")
    delete_by_prefix(prefix)
    yield
    delete_by_prefix(prefix)


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()

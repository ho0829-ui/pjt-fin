from __future__ import annotations

from collections.abc import Iterator

import pytest
from django.conf import settings

from apps.common.health import clear_ready_cache
from apps.common.redis import close_redis, delete_by_prefix


@pytest.fixture(autouse=True)
def _reset_ready_cache() -> Iterator[None]:
    clear_ready_cache()
    yield
    clear_ready_cache()


@pytest.fixture(scope="session", autouse=True)
def _cleanup_test_redis_prefix() -> Iterator[None]:
    yield
    prefix = getattr(settings, "REDIS_KEY_PREFIX", "")
    if prefix:
        try:
            delete_by_prefix(prefix)
        except Exception:
            pass
    close_redis()

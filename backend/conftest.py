from __future__ import annotations

from collections.abc import Iterator

import pytest
from django.conf import settings

from apps.common.cache import cache_off_key, reset_cache_state_for_tests
from apps.common.cache import invalidate as invalidate_public_cache
from apps.common.health import clear_ready_cache
from apps.common.redis import close_redis, delete_by_prefix, get_redis


@pytest.fixture(autouse=True)
def _reset_ready_cache() -> Iterator[None]:
    clear_ready_cache()
    yield
    clear_ready_cache()


@pytest.fixture(autouse=True)
def _clear_public_response_cache() -> Iterator[None]:
    """Empty the shared public GET cache and its cache-off flag before every test (D62).

    DB changes roll back per test, but ``cache:*`` keys would otherwise survive for the
    TTL and serve one test's data to the next. The control-room cache-off flag
    (``control:cache_off``, set with ``ex=30`` by tests that check the bypass) is
    deleted too, so tests may turn it on without cleaning up. Works without Redis:
    errors are swallowed and the outage state is reset afterwards.
    """
    if getattr(settings, "REDIS_KEY_PREFIX", ""):
        try:
            invalidate_public_cache()
        except Exception:
            pass
        try:
            get_redis().delete(cache_off_key())
        except Exception:
            pass
    reset_cache_state_for_tests()
    yield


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

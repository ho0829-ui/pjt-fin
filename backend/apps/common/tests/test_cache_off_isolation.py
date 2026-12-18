"""Regression (D62): a control-room cache-off flag must not leak into the next test.

B's work orders turn the flag on with ``get_redis().set(cache_off_key(), "1", ex=30)``
and do not clean it up. The two tests below run in file order: the first leaves the flag
behind exactly like that, the second expects a normal cache hit. The root ``conftest.py``
autouse fixture must delete the flag before every test. This module deliberately has no
cleanup of its own.
"""

from __future__ import annotations

from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory

from apps.common.cache import cache_off_key, cached_response
from apps.common.redis import get_redis

_PATH = "/api/v1/campus/map"


def _anon_get() -> Request:
    return Request(APIRequestFactory().get(_PATH))


def test_cache_off_isolation_1_flag_left_on_like_b_work_orders() -> None:
    get_redis().set(cache_off_key(), "1", ex=30)
    calls = 0

    def _builder() -> Response:
        nonlocal calls
        calls += 1
        return Response({"calls": calls})

    cached_response(_anon_get(), "campus", _builder)
    cached_response(_anon_get(), "campus", _builder)
    assert calls == 2  # flag on -> both requests bypass the cache
    # no cleanup on purpose


def test_cache_off_isolation_2_next_test_starts_without_flag_and_hits() -> None:
    assert get_redis().exists(cache_off_key()) == 0
    calls = 0

    def _builder() -> Response:
        nonlocal calls
        calls += 1
        return Response({"calls": calls})

    first = cached_response(_anon_get(), "campus", _builder)
    second = cached_response(_anon_get(), "campus", _builder)
    assert calls == 1
    assert first.data == second.data == {"calls": 1}

"""M2 regression (D62): the shared public cache must not leak between tests.

The two tests run in file order and hit the same cached path. Test DB changes roll back
per test, so without the root ``conftest.py`` autouse ``invalidate()`` the second test
would be served the first test's cached count. This module deliberately has no cache
cleanup of its own.
"""

from __future__ import annotations

import secrets

import pytest
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.common.cache import cached_public_get

_PATH = "/api/v1/probe/user-count"


class _UserCountView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @cached_public_get("labs")
    def get(self, request: Request) -> Response:
        return Response({"users": User.objects.count()})


def _make_users(prefix: str, count: int) -> None:
    for i in range(count):
        User.objects.create_user(
            email=f"{prefix}{i}@example.com",
            password=secrets.token_urlsafe(16),
            nickname=f"{prefix}{i}",
        )


def _get_count() -> int:
    response = _UserCountView.as_view()(APIRequestFactory().get(_PATH))
    return int(response.data["users"])


@pytest.mark.django_db
def test_cache_isolation_1_first_test_caches_one_user() -> None:
    _make_users("isoa", 1)
    assert _get_count() == 1


@pytest.mark.django_db
def test_cache_isolation_2_next_test_sees_its_own_db_state() -> None:
    _make_users("isob", 3)
    assert _get_count() == 3

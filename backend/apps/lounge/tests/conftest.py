from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tokens import issue_access_token
from apps.common.redis import delete_by_prefix
from apps.common.time import utc_now

VALID_PW = "CampusPass123"


@pytest.fixture(autouse=True)
def _clean_lounge_redis_keys() -> Iterator[None]:
    prefix = settings.REDIS_KEY_PREFIX
    assert prefix.startswith("test:")
    delete_by_prefix(prefix)
    yield
    delete_by_prefix(prefix)


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def make_user(db: None) -> Callable[..., User]:
    counter = {"n": 0}

    def _make(nickname: str | None = None, *, verified: bool = True) -> User:
        counter["n"] += 1
        n = counter["n"]
        return User.objects.create_user(
            email=f"lounge{n}@example.com",
            password=VALID_PW,
            nickname=nickname or f"lounger{n}",
            email_verified_at=utc_now() if verified else None,
        )

    return _make


def auth(user: User) -> dict[str, str]:
    tok, _ = issue_access_token(user)
    return {"HTTP_AUTHORIZATION": f"Bearer {tok}"}

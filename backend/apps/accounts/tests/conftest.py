from __future__ import annotations

import re
from collections.abc import Iterator
from urllib.parse import parse_qs, urlsplit

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.common.redis import delete_by_prefix


@pytest.fixture(autouse=True)
def _clean_auth_redis_keys() -> Iterator[None]:
    """Delete only keys created under this test session's own Redis prefix between tests."""
    prefix = settings.REDIS_KEY_PREFIX
    assert prefix.startswith("test:")
    delete_by_prefix(prefix)
    yield
    delete_by_prefix(prefix)


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


def extract_query_token(email_body: str) -> str:
    match = re.search(r"https?://[^\s<>\"']+", email_body)
    assert match is not None, f"No link found in email body: {email_body}"
    parsed = urlsplit(match.group(0))
    tokens = parse_qs(parsed.query).get("token", [])
    assert len(tokens) == 1, f"Expected single ?token= in {match.group(0)}"
    return tokens[0]

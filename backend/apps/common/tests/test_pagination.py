from __future__ import annotations

import base64
import secrets
from datetime import UTC, datetime

import pytest
from django.test import Client, override_settings

from apps.accounts.models import User


def _urlsafe_token(querystring: str) -> str:
    return base64.urlsafe_b64encode(querystring.encode("ascii")).rstrip(b"=").decode("ascii")


@pytest.mark.django_db
@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_cursor_pagination_default_limit_urlsafe_token_and_full_traversal(client: Client) -> None:
    password = secrets.token_urlsafe(16)
    created_ids: list[int] = []
    for idx in range(25):
        user = User.objects.create_user(
            email=f"page-user-{idx}@example.com",
            password=password,
            nickname=f"pager{idx}",
        )
        created_ids.append(user.id)

    first = client.get("/api/v1/_test/users")
    assert first.status_code == 200
    body1 = first.json()
    assert "users" in body1["data"]
    assert len(body1["data"]["users"]) == 20
    next_cursor = body1["meta"]["next_cursor"]
    assert isinstance(next_cursor, str) and next_cursor
    assert "=" not in next_cursor
    assert "+" not in next_cursor
    assert "/" not in next_cursor

    second = client.get("/api/v1/_test/users", {"cursor": next_cursor})
    assert second.status_code == 200
    body2 = second.json()
    assert len(body2["data"]["users"]) == 5
    assert body2["meta"]["next_cursor"] is None

    collected_ids = [item["id"] for item in body1["data"]["users"]] + [
        item["id"] for item in body2["data"]["users"]
    ]
    assert len(collected_ids) == len(set(collected_ids)) == 25
    assert set(collected_ids) == set(created_ids)


@pytest.mark.django_db
@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_cursor_pagination_limit_100_allowed_and_tie_rows_traversal(client: Client) -> None:
    password = secrets.token_urlsafe(16)
    same_ts = datetime(2026, 12, 11, 12, 0, 0, tzinfo=UTC)
    created_ids = [
        User.objects.create_user(
            email=f"tie-user-{idx}@example.com",
            password=password,
            nickname=f"tieuser{idx}",
        ).id
        for idx in range(7)
    ]
    User.objects.filter(id__in=created_ids).update(created_at=same_ts)

    max_resp = client.get("/api/v1/_test/users-by-date", {"limit": 100})
    assert max_resp.status_code == 200
    assert len(max_resp.json()["data"]["users"]) == 7
    assert max_resp.json()["meta"]["next_cursor"] is None

    cursor: str | None = None
    seen: list[int] = []
    while True:
        params: dict[str, object] = {"limit": 3}
        if cursor is not None:
            params["cursor"] = cursor
        resp = client.get("/api/v1/_test/users-by-date", params)
        assert resp.status_code == 200
        payload = resp.json()
        seen.extend(item["id"] for item in payload["data"]["users"])
        cursor = payload["meta"]["next_cursor"]
        if cursor is None:
            break

    assert len(seen) == len(set(seen)) == 7
    assert set(seen) == set(created_ids)


@pytest.mark.django_db
@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
@pytest.mark.parametrize("bad_limit", ["0", "-5", "101", "abc"])
def test_cursor_pagination_invalid_limit_returns_400(client: Client, bad_limit: str) -> None:
    response = client.get("/api/v1/_test/users", {"limit": bad_limit})

    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_FAILED"
    assert "limit" in body["error"]["details"]
    assert body["error"]["trace_id"]


@pytest.mark.django_db
@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
@pytest.mark.parametrize(
    "bad_cursor",
    [
        "not-a-valid-cursor!!!",
        "cD0xMA==",  # padded base64 rejected
        _urlsafe_token("p=abc"),  # non-numeric id
        _urlsafe_token("p=1e5"),  # scientific notation
        _urlsafe_token("p="),  # empty position
        _urlsafe_token("o=-1&p=1"),  # negative offset
        _urlsafe_token("x=1"),  # unknown key
        _urlsafe_token("r=2&p=1"),  # invalid reverse flag
    ],
)
def test_cursor_pagination_tampered_numeric_cursor_returns_400(
    client: Client,
    bad_cursor: str,
) -> None:
    response = client.get("/api/v1/_test/users", {"cursor": bad_cursor})

    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_FAILED"
    assert "cursor" in body["error"]["details"]


@pytest.mark.django_db
@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_cursor_pagination_tampered_datetime_cursor_returns_400(client: Client) -> None:
    bad_cursor = _urlsafe_token("p=not-a-date")
    response = client.get("/api/v1/_test/users-by-date", {"cursor": bad_cursor})

    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_FAILED"
    assert "cursor" in body["error"]["details"]


@pytest.mark.django_db
@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
@pytest.mark.parametrize(
    "bad_cursor",
    [
        _urlsafe_token("p=%00"),
        _urlsafe_token("p=abc%00def"),
        _urlsafe_token("p=abc%07def"),
    ],
)
def test_cursor_pagination_text_ordering_rejects_nul_and_control_chars(
    client: Client,
    bad_cursor: str,
) -> None:
    response = client.get("/api/v1/_test/users-by-nickname", {"cursor": bad_cursor})

    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_FAILED"
    assert "cursor" in body["error"]["details"]

from __future__ import annotations

from typing import Any

import pytest
from django.core import mail
from django.db import IntegrityError
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts import services
from apps.accounts.models import User
from apps.accounts.tests.conftest import extract_query_token
from apps.accounts.web import AUTH_COOKIE_PATH, REFRESH_COOKIE
from apps.common.redis import get_redis

VALID_PW = "CampusPass123"


@pytest.mark.django_db
def test_signup_returns_201_auth_session_cookie_and_sends_verification_mail(
    api_client: APIClient,
    django_capture_on_commit_callbacks: Any,
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        res = api_client.post(
            "/api/v1/auth/signup",
            {
                "email": "New.User@Example.COM",
                "password": VALID_PW,
                "nickname": "새연구원",
            },
            format="json",
        )

    assert res.status_code == 201
    body = res.json()
    assert body["meta"] == {}
    data = body["data"]
    assert data["token_type"] == "Bearer"
    assert data["expires_in"] == 15 * 60
    assert data["access_token"].count(".") == 2
    assert "refresh_token" not in data

    user_data = data["user"]
    assert user_data["email"] == "new.user@example.com"
    assert user_data["nickname"] == "새연구원"
    assert user_data["role"] == "user"
    assert user_data["email_verified"] is False
    assert user_data["auth_provider"] == "local"

    cookie = res.cookies[REFRESH_COOKIE]
    assert "." in cookie.value
    assert cookie["httponly"] is True
    assert cookie["path"] == AUTH_COOKIE_PATH
    assert cookie["samesite"] == "Lax"
    assert not cookie["secure"]

    assert len(mail.outbox) == 1
    sent = mail.outbox[0]
    assert sent.to == ["new.user@example.com"]
    assert "/auth/verify-email?token=" in sent.body
    token = extract_query_token(sent.body)
    assert "." in token


@pytest.mark.django_db
@override_settings(AUTH_COOKIE_SECURE=True)
def test_signup_cookie_sets_secure_flag_in_production_mode(api_client: APIClient) -> None:
    res = api_client.post(
        "/api/v1/auth/signup",
        {"email": "sec@example.com", "password": VALID_PW, "nickname": "보안쿠키"},
        format="json",
    )
    assert res.status_code == 201
    assert res.cookies[REFRESH_COOKIE]["secure"] is True


@pytest.mark.django_db
def test_signup_conflict_email_and_nickname_case_insensitive(api_client: APIClient) -> None:
    User.objects.create_user(
        email="Taken@Example.com",
        password=VALID_PW,
        nickname="TakenNick",
    )

    email_res = api_client.post(
        "/api/v1/auth/signup",
        {"email": "taken@example.com", "password": VALID_PW, "nickname": "other_nick"},
        format="json",
    )
    assert email_res.status_code == 409
    assert email_res.json()["error"]["code"] == "EMAIL_TAKEN"

    nick_res = api_client.post(
        "/api/v1/auth/signup",
        {"email": "unique@example.com", "password": VALID_PW, "nickname": "takennick"},
        format="json",
    )
    assert nick_res.status_code == 409
    assert nick_res.json()["error"]["code"] == "NICKNAME_TAKEN"


@pytest.mark.django_db
def test_signup_concurrent_nickname_race_maps_integrity_error_to_409(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Simulate a concurrent signup that passed the pre-check and hit the DB unique index.
    monkeypatch.setattr(services, "_nickname_exists", lambda *_args, **_kwargs: False)

    def _raise_race(*_args: Any, **_kwargs: Any) -> User:
        raise IntegrityError(
            'duplicate key value violates unique constraint "accounts_user_nickname_ci_uniq"'
        )

    monkeypatch.setattr(User.objects, "create_user", _raise_race)

    res = api_client.post(
        "/api/v1/auth/signup",
        {"email": "race@example.com", "password": VALID_PW, "nickname": "race_nick"},
        format="json",
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "NICKNAME_TAKEN"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("payload", "bad_field"),
    [
        ({"email": "not-an-email", "password": VALID_PW, "nickname": "valid01"}, "email"),
        ({"email": "a@example.com", "password": "short1", "nickname": "valid01"}, "password"),
        ({"email": "a@example.com", "password": "onlyletters", "nickname": "valid01"}, "password"),
        ({"email": "a@example.com", "password": "12345678", "nickname": "valid01"}, "password"),
        (
            {"email": "a@example.com", "password": "a" * 127 + "12", "nickname": "valid01"},
            "password",
        ),
        ({"email": "a@example.com", "password": VALID_PW, "nickname": "a"}, "nickname"),
        ({"email": "a@example.com", "password": VALID_PW, "nickname": "a" * 13}, "nickname"),
        ({"email": "a@example.com", "password": VALID_PW, "nickname": "admin"}, "nickname"),
        ({"email": "a@example.com", "password": VALID_PW, "nickname": "bad!nick"}, "nickname"),
        ({"email": "a@example.com", "password": VALID_PW, "nickname": "ab\u200bcd"}, "nickname"),
    ],
)
def test_signup_validation_boundaries_return_400_with_field_details(
    api_client: APIClient,
    payload: dict[str, str],
    bad_field: str,
) -> None:
    res = api_client.post("/api/v1/auth/signup", payload, format="json")
    assert res.status_code == 400
    err = res.json()["error"]
    assert err["code"] == "VALIDATION_FAILED"
    assert bad_field in err["details"]
    assert isinstance(err["details"][bad_field], list)


@pytest.mark.django_db
def test_signup_ip_rate_limit_returns_429(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(services, "SIGNUP_RATE_PER_MIN", 2)

    for idx in range(2):
        res = api_client.post(
            "/api/v1/auth/signup",
            {
                "email": f"rl{idx}@example.com",
                "password": VALID_PW,
                "nickname": f"rluser{idx}",
            },
            format="json",
        )
        assert res.status_code == 201

    limited = api_client.post(
        "/api/v1/auth/signup",
        {"email": "rl2@example.com", "password": VALID_PW, "nickname": "rluser2"},
        format="json",
    )
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"
    assert int(limited["Retry-After"]) >= 1
    assert limited["X-RateLimit-Remaining"] == "0"


@pytest.mark.django_db
def test_login_allows_unverified_and_returns_identical_401_for_unknown_or_wrong_pw(
    api_client: APIClient,
) -> None:
    User.objects.create_user(
        email="login@example.com",
        password=VALID_PW,
        nickname="loginuser",
    )

    ok = api_client.post(
        "/api/v1/auth/login",
        {"email": "LOGIN@example.com", "password": VALID_PW},
        format="json",
    )
    assert ok.status_code == 200
    assert ok.json()["data"]["user"]["email_verified"] is False
    assert REFRESH_COOKIE in ok.cookies

    wrong_pw = api_client.post(
        "/api/v1/auth/login",
        {"email": "login@example.com", "password": "WrongPassword1"},
        format="json",
    )
    unknown = api_client.post(
        "/api/v1/auth/login",
        {"email": "nobody@example.com", "password": "WrongPassword1"},
        format="json",
    )
    assert wrong_pw.status_code == 401
    assert unknown.status_code == 401
    assert wrong_pw.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"
    assert unknown.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"
    assert wrong_pw.json()["error"]["message"] == unknown.json()["error"]["message"]


@pytest.mark.django_db
def test_login_locks_after_five_failures_and_unlocks_after_window(api_client: APIClient) -> None:
    User.objects.create_user(
        email="lock@example.com",
        password=VALID_PW,
        nickname="lockuser",
    )

    for attempt in range(4):
        res = api_client.post(
            "/api/v1/auth/login",
            {"email": "lock@example.com", "password": f"WrongPass{attempt}"},
            format="json",
        )
        assert res.status_code == 401

    locked = api_client.post(
        "/api/v1/auth/login",
        {"email": "lock@example.com", "password": "WrongPass5"},
        format="json",
    )
    assert locked.status_code == 423
    assert locked.json()["error"]["code"] == "ACCOUNT_LOCKED"
    assert int(locked["Retry-After"]) >= 1

    # Even the correct password is blocked while locked.
    still_locked = api_client.post(
        "/api/v1/auth/login",
        {"email": "lock@example.com", "password": VALID_PW},
        format="json",
    )
    assert still_locked.status_code == 423

    # Unknown email hits the same lockout path after 5 failures.
    for attempt in range(4):
        res = api_client.post(
            "/api/v1/auth/login",
            {"email": "ghost@example.com", "password": f"WrongPass{attempt}"},
            format="json",
        )
        assert res.status_code == 401
    ghost_locked = api_client.post(
        "/api/v1/auth/login",
        {"email": "ghost@example.com", "password": "WrongPass5"},
        format="json",
    )
    assert ghost_locked.status_code == 423

    # Simulate 15-minute TTL expiration -> login succeeds again.
    get_redis().delete(services._auth_fail_key("lock@example.com"))
    unlocked = api_client.post(
        "/api/v1/auth/login",
        {"email": "lock@example.com", "password": VALID_PW},
        format="json",
    )
    assert unlocked.status_code == 200


@pytest.mark.django_db
def test_login_ip_rate_limit_returns_429(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(services, "LOGIN_RATE_PER_MIN", 2)

    for idx in range(2):
        res = api_client.post(
            "/api/v1/auth/login",
            {"email": f"u{idx}@example.com", "password": VALID_PW},
            format="json",
        )
        assert res.status_code == 401

    limited = api_client.post(
        "/api/v1/auth/login",
        {"email": "u3@example.com", "password": VALID_PW},
        format="json",
    )
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"

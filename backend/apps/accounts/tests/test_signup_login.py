from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import redis
from django.conf import settings
from django.core import mail
from django.db import IntegrityError, connection
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts import services
from apps.accounts.models import User
from apps.accounts.tests.conftest import extract_query_token
from apps.accounts.web import AUTH_COOKIE_PATH, REFRESH_COOKIE
from apps.common.redis import get_redis, rkey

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


@pytest.mark.django_db
def test_login_and_signup_reject_form_and_multipart_csrf_with_415_and_evil_origin_403_m1(
    api_client: APIClient,
) -> None:
    User.objects.create_user(email="csrf@example.com", password=VALID_PW, nickname="csrfusr")

    # Form-encoded POSTs are rejected with 415 (no refresh cookie set).
    form_login = api_client.post(
        "/api/v1/auth/login",
        data=f"email=csrf@example.com&password={VALID_PW}",
        content_type="application/x-www-form-urlencoded",
    )
    assert form_login.status_code == 415
    assert REFRESH_COOKIE not in form_login.cookies

    form_signup = api_client.post(
        "/api/v1/auth/signup",
        data=f"email=csrf2@example.com&password={VALID_PW}&nickname=csrfusr2",
        content_type="application/x-www-form-urlencoded",
    )
    assert form_signup.status_code == 415
    assert REFRESH_COOKIE not in form_signup.cookies

    # Multipart POSTs are also rejected with 415.
    mp_login = api_client.post(
        "/api/v1/auth/login",
        {"email": "csrf@example.com", "password": VALID_PW},
        format="multipart",
    )
    assert mp_login.status_code == 415
    assert REFRESH_COOKIE not in mp_login.cookies

    mp_signup = api_client.post(
        "/api/v1/auth/signup",
        {"email": "csrf3@example.com", "password": VALID_PW, "nickname": "csrfusr3"},
        format="multipart",
    )
    assert mp_signup.status_code == 415

    # Defense-in-depth: disallowed Origin on JSON login/signup -> 403 FORBIDDEN.
    evil_login = api_client.post(
        "/api/v1/auth/login",
        {"email": "csrf@example.com", "password": VALID_PW},
        format="json",
        HTTP_ORIGIN="https://evil.example",
    )
    assert evil_login.status_code == 403
    assert evil_login.json()["error"]["code"] == "FORBIDDEN"

    evil_signup = api_client.post(
        "/api/v1/auth/signup",
        {"email": "csrf4@example.com", "password": VALID_PW, "nickname": "csrfusr4"},
        format="json",
        HTTP_ORIGIN="https://evil.example",
    )
    assert evil_signup.status_code == 403
    assert evil_signup.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.django_db(transaction=True)
def test_login_lockout_is_atomic_under_20_concurrent_threads_m2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    User.objects.create_user(email="race-lock@example.com", password=VALID_PW, nickname="racelock")

    eval_lock = threading.Lock()
    eval_count = 0
    original_check = User.check_password

    def _counting_check(self: User, raw_password: str) -> bool:
        nonlocal eval_count
        with eval_lock:
            eval_count += 1
        return original_check(self, raw_password)

    monkeypatch.setattr(User, "check_password", _counting_check)

    def _attempt(idx: int) -> int:
        try:
            client = APIClient()
            res = client.post(
                "/api/v1/auth/login",
                {"email": "race-lock@example.com", "password": f"WrongPass{idx}"},
                format="json",
                REMOTE_ADDR=f"10.0.1.{idx + 1}",
            )
            return res.status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=20) as pool:
        statuses = list(pool.map(_attempt, range(20)))

    assert eval_count <= 5
    counter = int(get_redis().get(services._auth_fail_key("race-lock@example.com")) or 0)
    assert counter <= 5
    assert statuses.count(401) == 4
    assert statuses.count(423) == 16

    # After lockout, even the correct password gets 423 without evaluating password.
    before_evals = eval_count
    client = APIClient()
    right = client.post(
        "/api/v1/auth/login",
        {"email": "race-lock@example.com", "password": VALID_PW},
        format="json",
        REMOTE_ADDR="10.0.2.1",
    )
    assert right.status_code == 423
    assert eval_count == before_evals


@pytest.mark.django_db
def test_redis_outage_maps_login_and_signup_to_503_without_db_mutation_m3(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)

    class _BrokenRedis:
        def eval(self, *_args: Any, **_kwargs: Any) -> Any:
            raise redis.exceptions.ConnectionError("Connection refused")

    broken = _BrokenRedis()
    monkeypatch.setattr("apps.common.ratelimit.get_redis", lambda: broken)
    monkeypatch.setattr("apps.accounts.services.get_redis", lambda: broken)

    before_users = User.objects.count()
    s_res = api_client.post(
        "/api/v1/auth/signup",
        {"email": "outage@example.com", "password": VALID_PW, "nickname": "outageusr"},
        format="json",
    )
    l_res = api_client.post(
        "/api/v1/auth/login",
        {"email": "outage@example.com", "password": VALID_PW},
        format="json",
    )

    assert s_res.status_code == 503
    assert s_res.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert l_res.status_code == 503
    assert l_res.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert User.objects.count() == before_users
    redis_warnings = [r for r in caplog.records if "Redis dependency unavailable" in r.getMessage()]
    assert len(redis_warnings) >= 2
    assert all(r.levelno == logging.WARNING and r.exc_info is None for r in redis_warnings)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "bad_email",
    ["dup@\uff45xample.com", "dup@exam\xadple.com", "유저@example.com"],
)
def test_non_ascii_and_idn_emails_rejected_across_auth_endpoints_l3(
    api_client: APIClient,
    bad_email: str,
) -> None:
    endpoints = [
        ("/api/v1/auth/signup", {"email": bad_email, "password": VALID_PW, "nickname": "idnusr"}),
        ("/api/v1/auth/login", {"email": bad_email, "password": VALID_PW}),
        ("/api/v1/auth/verify-email/resend", {"email": bad_email}),
        ("/api/v1/auth/password/reset", {"email": bad_email}),
    ]
    for url, payload in endpoints:
        res = api_client.post(url, payload, format="json")
        assert res.status_code == 400, f"Expected 400 for {url} with {bad_email!r}"
        err = res.json()["error"]
        assert err["code"] == "VALIDATION_FAILED"
        assert "email" in err["details"]


@pytest.mark.django_db
def test_signup_email_constraint_race_with_nickname_in_email_maps_to_email_taken_l5(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Real Postgres accounts_user_email_ci_uniq IntegrityError when email contains "nickname".
    User.objects.create_user(
        email="nickname@example.com",
        password=VALID_PW,
        nickname="firstowner",
    )
    monkeypatch.setattr(services, "_active_user_by_email", lambda *_a, **_kw: None)

    res = api_client.post(
        "/api/v1/auth/signup",
        {"email": "nickname@example.com", "password": VALID_PW, "nickname": "goodnick"},
        format="json",
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "EMAIL_TAKEN"


@pytest.mark.django_db
@override_settings(TRUSTED_PROXY_HOPS=2)
def test_rate_limit_integration_uses_trusted_proxy_hops(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(services, "LOGIN_RATE_PER_MIN", 2)

    for _ in range(2):
        r = api_client.post(
            "/api/v1/auth/login",
            {"email": "a@example.com", "password": VALID_PW},
            format="json",
            REMOTE_ADDR="10.0.0.1",
            HTTP_X_FORWARDED_FOR="203.0.113.10, 198.51.100.1",
        )
        assert r.status_code == 401

    # Same resolved client IP (203.0.113.10) -> 429 even if last proxy IP changes.
    blocked = api_client.post(
        "/api/v1/auth/login",
        {"email": "a@example.com", "password": VALID_PW},
        format="json",
        REMOTE_ADDR="10.0.0.1",
        HTTP_X_FORWARDED_FOR="203.0.113.10, 198.51.100.2",
    )
    assert blocked.status_code == 429

    # Different resolved client IP (203.0.113.20) gets its own bucket -> 401.
    other_ip = api_client.post(
        "/api/v1/auth/login",
        {"email": "a@example.com", "password": VALID_PW},
        format="json",
        REMOTE_ADDR="10.0.0.1",
        HTTP_X_FORWARDED_FOR="203.0.113.20, 198.51.100.2",
    )
    assert other_ip.status_code == 401


@pytest.mark.django_db
def test_auth_flow_logs_do_not_leak_email_password_or_tokens(
    api_client: APIClient,
    django_capture_on_commit_callbacks: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    email = "pii.secret.user@example.com"
    password = "UniquePassword999"

    with django_capture_on_commit_callbacks(execute=True):
        s_res = api_client.post(
            "/api/v1/auth/signup",
            {"email": email, "password": password, "nickname": "logcheck"},
            format="json",
        )
    assert s_res.status_code == 201
    access = s_res.json()["data"]["access_token"]
    refresh_cookie = s_res.cookies[REFRESH_COOKIE].value
    refresh_secret = refresh_cookie.split(".")[1]
    verify_token = extract_query_token(mail.outbox[0].body)

    api_client.post("/api/v1/auth/verify-email", {"token": verify_token}, format="json")
    api_client.post(
        "/api/v1/auth/login",
        {"email": email, "password": "WrongPassword1"},
        format="json",
    )
    api_client.post("/api/v1/auth/login", {"email": email, "password": password}, format="json")
    api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=settings.DOMAIN)
    # Trigger reuse detection outside grace
    sid = refresh_cookie.split(".")[0]
    get_redis().hset(rkey("auth", "refresh", sid), "rotated_at", "1")
    api_client.cookies[REFRESH_COOKIE] = refresh_cookie
    api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=settings.DOMAIN)

    joined = "\n".join(rec.getMessage() for rec in caplog.records)
    for sensitive in (email, password, access, refresh_secret, verify_token):
        assert sensitive not in joined

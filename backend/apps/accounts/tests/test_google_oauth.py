from __future__ import annotations

import logging
import secrets
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts import google_oauth
from apps.accounts.models import SocialAccount, User
from apps.accounts.web import OAUTH_STATE_COOKIE, OAUTH_STATE_COOKIE_PATH, REFRESH_COOKIE
from apps.common.redis import get_redis, rkey

TEST_GOOGLE_CLIENT_ID = f"test-client-{secrets.token_urlsafe(8)}"
TEST_GOOGLE_CLIENT_SECRET = secrets.token_urlsafe(24)


def _mock_google_transport(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> None:
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        google_oauth,
        "make_http_client",
        lambda: httpx.Client(transport=transport, timeout=10.0),
    )


def _ok_google_handler(
    *,
    sub: str,
    email: str,
    name: str = "구글연구원",
    email_verified: bool = True,
    expected_verifier: str | None = None,
) -> Callable[[httpx.Request], httpx.Response]:
    fake_access = secrets.token_urlsafe(24)

    def _handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == google_oauth.GOOGLE_TOKEN_URL:
            form = parse_qs(request.content.decode("utf-8"))
            if expected_verifier is not None:
                assert form.get("code_verifier") == [expected_verifier]
            assert form.get("client_id") == [TEST_GOOGLE_CLIENT_ID]
            assert form.get("client_secret") == [TEST_GOOGLE_CLIENT_SECRET]
            return httpx.Response(200, json={"access_token": fake_access, "token_type": "Bearer"})
        if str(request.url) == google_oauth.GOOGLE_USERINFO_URL:
            assert request.headers.get("Authorization") == f"Bearer {fake_access}"
            return httpx.Response(
                200,
                json={
                    "sub": sub,
                    "email": email,
                    "email_verified": email_verified,
                    "name": name,
                },
            )
        raise AssertionError(f"Unexpected external URL: {request.url}")

    return _handler


@pytest.mark.django_db
@override_settings(
    GOOGLE_CLIENT_ID=TEST_GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET=TEST_GOOGLE_CLIENT_SECRET,
    GOOGLE_REDIRECT_URI="http://localhost:5173/auth/google/done",
)
def test_google_start_and_new_account_creation_201_then_existing_login_200(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start_res = api_client.get("/api/v1/auth/google/start")
    assert start_res.status_code == 200
    authorize_url = start_res.json()["data"]["authorize_url"]
    parsed = urlsplit(authorize_url)
    qs = parse_qs(parsed.query)

    assert parsed.netloc == "accounts.google.com"
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["redirect_uri"] == ["http://localhost:5173/auth/google/done"]
    state = qs["state"][0]

    state_cookie = start_res.cookies[OAUTH_STATE_COOKIE]
    assert state_cookie.value == state
    assert state_cookie["httponly"] is True
    assert state_cookie["path"] == OAUTH_STATE_COOKIE_PATH

    verifier = get_redis().get(rkey("auth", "google", "state", state))
    assert verifier is not None

    _mock_google_transport(
        monkeypatch,
        _ok_google_handler(
            sub="google-sub-001",
            email="GUser@Example.com",
            name="홍길동",
            email_verified=True,
            expected_verifier=verifier,
        ),
    )

    api_client.cookies[OAUTH_STATE_COOKIE] = state
    cb_new = api_client.post(
        "/api/v1/auth/google",
        {"code": "auth-code-1", "state": state},
        format="json",
    )
    assert cb_new.status_code == 201
    data = cb_new.json()["data"]
    assert data["user"]["email"] == "guser@example.com"
    assert data["user"]["auth_provider"] == "google"
    assert data["user"]["email_verified"] is True
    assert REFRESH_COOKIE in cb_new.cookies
    assert cb_new.cookies[OAUTH_STATE_COOKIE].value == ""
    assert SocialAccount.objects.filter(provider="google", uid="google-sub-001").exists()

    # Reusing the consumed state fails with 400.
    api_client.cookies[OAUTH_STATE_COOKIE] = state
    reused = api_client.post(
        "/api/v1/auth/google",
        {"code": "auth-code-1", "state": state},
        format="json",
    )
    assert reused.status_code == 400

    # Second login with the same Google sub returns 200 (existing account).
    start2 = api_client.get("/api/v1/auth/google/start")
    state2 = start2.cookies[OAUTH_STATE_COOKIE].value
    _mock_google_transport(
        monkeypatch,
        _ok_google_handler(sub="google-sub-001", email="guser@example.com", name="홍길동"),
    )
    api_client.cookies[OAUTH_STATE_COOKIE] = state2
    cb_existing = api_client.post(
        "/api/v1/auth/google",
        {"code": "auth-code-2", "state": state2},
        format="json",
    )
    assert cb_existing.status_code == 200
    assert cb_existing.json()["data"]["user"]["id"] == data["user"]["id"]
    assert User.objects.filter(email="guser@example.com").count() == 1


@pytest.mark.django_db
@override_settings(
    GOOGLE_CLIENT_ID=TEST_GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET=TEST_GOOGLE_CLIENT_SECRET,
)
def test_google_state_mismatch_returns_400(api_client: APIClient) -> None:
    start_res = api_client.get("/api/v1/auth/google/start")
    state = start_res.cookies[OAUTH_STATE_COOKIE].value

    api_client.cookies[OAUTH_STATE_COOKIE] = "wrong-cookie-state"
    mismatch = api_client.post(
        "/api/v1/auth/google",
        {"code": "auth-code-1", "state": state},
        format="json",
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.django_db
@override_settings(
    GOOGLE_CLIENT_ID=TEST_GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET=TEST_GOOGLE_CLIENT_SECRET,
)
def test_google_same_email_local_account_returns_409_no_auto_link_d55(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    User.objects.create_user(
        email="local@example.com",
        password="LocalPassword1",
        nickname="localuser",
    )
    start_res = api_client.get("/api/v1/auth/google/start")
    state = start_res.cookies[OAUTH_STATE_COOKIE].value

    _mock_google_transport(
        monkeypatch,
        _ok_google_handler(sub="google-sub-conflict", email="LOCAL@example.com"),
    )
    api_client.cookies[OAUTH_STATE_COOKIE] = state
    res = api_client.post(
        "/api/v1/auth/google",
        {"code": "auth-code-conflict", "state": state},
        format="json",
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "EMAIL_TAKEN"
    assert not SocialAccount.objects.filter(uid="google-sub-conflict").exists()


@pytest.mark.django_db
@override_settings(
    GOOGLE_CLIENT_ID=TEST_GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET=TEST_GOOGLE_CLIENT_SECRET,
)
def test_google_unverified_email_is_rejected_with_403_and_creates_no_account_m4(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start_res = api_client.get("/api/v1/auth/google/start")
    state = start_res.cookies[OAUTH_STATE_COOKIE].value

    _mock_google_transport(
        monkeypatch,
        _ok_google_handler(
            sub="google-sub-unv",
            email="victim@corp.example",
            name="Alice",
            email_verified=False,
        ),
    )
    api_client.cookies[OAUTH_STATE_COOKIE] = state
    res = api_client.post(
        "/api/v1/auth/google",
        {"code": "auth-code-unv", "state": state},
        format="json",
    )
    assert res.status_code == 403
    err = res.json()["error"]
    assert err["code"] == "FORBIDDEN"
    assert err["message"] == "이메일 인증이 된 Google 계정만 사용할 수 있어요."
    assert not User.objects.filter(email="victim@corp.example").exists()
    assert not SocialAccount.objects.filter(uid="google-sub-unv").exists()

    # True owner can still register locally with that email (pre-hijacking prevented).
    local = api_client.post(
        "/api/v1/auth/signup",
        {"email": "victim@corp.example", "password": "OwnerPassword1", "nickname": "trueowner"},
        format="json",
    )
    assert local.status_code == 201


@pytest.mark.django_db
@override_settings(
    GOOGLE_CLIENT_ID=TEST_GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET=TEST_GOOGLE_CLIENT_SECRET,
)
def test_google_nickname_collision_appends_suffix(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    User.objects.create_user(
        email="other@example.com",
        password="LocalPassword1",
        nickname="Alice",
    )

    start_res = api_client.get("/api/v1/auth/google/start")
    state = start_res.cookies[OAUTH_STATE_COOKIE].value

    _mock_google_transport(
        monkeypatch,
        _ok_google_handler(
            sub="google-sub-nick",
            email="alice.google@example.com",
            name="Alice",
            email_verified=True,
        ),
    )
    api_client.cookies[OAUTH_STATE_COOKIE] = state
    res = api_client.post(
        "/api/v1/auth/google",
        {"code": "auth-code-nick", "state": state},
        format="json",
    )
    assert res.status_code == 201
    user_data = res.json()["data"]["user"]
    assert user_data["email_verified"] is True
    assert user_data["nickname"] == "Alice1"


@pytest.mark.django_db
@override_settings(
    GOOGLE_CLIENT_ID=TEST_GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET=TEST_GOOGLE_CLIENT_SECRET,
)
def test_google_suspended_user_gets_403_and_preserves_social_link_l4(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suspended = User(email="susp@example.com", nickname="suspuser", is_active=False)
    suspended.set_unusable_password()
    suspended.save()
    SocialAccount.objects.create(
        provider="google",
        uid="google-sub-susp",
        user=suspended,
        email="susp@example.com",
    )

    start1 = api_client.get("/api/v1/auth/google/start")
    state1 = start1.cookies[OAUTH_STATE_COOKIE].value
    _mock_google_transport(
        monkeypatch,
        _ok_google_handler(sub="google-sub-susp", email="susp@example.com", email_verified=True),
    )
    api_client.cookies[OAUTH_STATE_COOKIE] = state1
    res_susp = api_client.post(
        "/api/v1/auth/google",
        {"code": "c1", "state": state1},
        format="json",
    )
    assert res_susp.status_code == 403
    assert res_susp.json()["error"]["code"] == "FORBIDDEN"
    # SocialAccount must NOT be deleted for a suspended (non-deleted) user.
    assert SocialAccount.objects.filter(provider="google", uid="google-sub-susp").exists()

    # Once unsuspended, Google login succeeds again with 200.
    suspended.is_active = True
    suspended.save(update_fields=["is_active", "updated_at"])
    start2 = api_client.get("/api/v1/auth/google/start")
    state2 = start2.cookies[OAUTH_STATE_COOKIE].value
    _mock_google_transport(
        monkeypatch,
        _ok_google_handler(sub="google-sub-susp", email="susp@example.com", email_verified=True),
    )
    api_client.cookies[OAUTH_STATE_COOKIE] = state2
    res_ok = api_client.post(
        "/api/v1/auth/google",
        {"code": "c2", "state": state2},
        format="json",
    )
    assert res_ok.status_code == 200
    assert res_ok.json()["data"]["user"]["id"] == suspended.id


@pytest.mark.django_db
@override_settings(
    GOOGLE_CLIENT_ID=TEST_GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET=TEST_GOOGLE_CLIENT_SECRET,
)
def test_google_concurrent_social_uid_race_resolves_to_200_login_l5(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Real Postgres accounts_socialaccount_provider_uid_uniq race:
    # Existing SocialAccount already committed by concurrent tab; first lookup misses,
    # INSERT hits the real DB unique constraint, and _create_google_user recovers to 200 login.
    existing = User(email="raceg-prev@example.com", nickname="racegusr")
    existing.set_unusable_password()
    existing.save()
    SocialAccount.objects.create(
        provider="google",
        uid="google-sub-race",
        user=existing,
        email="raceg-prev@example.com",
    )

    lookups = 0
    original_select_related = SocialAccount.objects.select_related

    def _miss_first_lookup(*args: Any, **kwargs: Any) -> Any:
        nonlocal lookups
        lookups += 1
        if lookups == 1:
            return SocialAccount.objects.none()
        return original_select_related(*args, **kwargs)

    monkeypatch.setattr(SocialAccount.objects, "select_related", _miss_first_lookup)

    start_res = api_client.get("/api/v1/auth/google/start")
    state = start_res.cookies[OAUTH_STATE_COOKIE].value
    _mock_google_transport(
        monkeypatch,
        _ok_google_handler(
            sub="google-sub-race",
            email="raceg-new@example.com",
            email_verified=True,
        ),
    )
    api_client.cookies[OAUTH_STATE_COOKIE] = state
    res = api_client.post(
        "/api/v1/auth/google",
        {"code": "code-race", "state": state},
        format="json",
    )
    assert res.status_code == 200
    assert res.json()["data"]["user"]["id"] == existing.id


@pytest.mark.django_db
@override_settings(
    GOOGLE_CLIENT_ID=TEST_GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET=TEST_GOOGLE_CLIENT_SECRET,
)
def test_google_start_and_exchange_reject_disallowed_origin_header_m1(
    api_client: APIClient,
) -> None:
    s_res = api_client.get("/api/v1/auth/google/start", HTTP_ORIGIN="https://evil.example")
    assert s_res.status_code == 403
    assert s_res.json()["error"]["code"] == "FORBIDDEN"

    e_res = api_client.post(
        "/api/v1/auth/google",
        {"code": "c", "state": "s"},
        format="json",
        HTTP_ORIGIN="https://evil.example",
    )
    assert e_res.status_code == 403
    assert e_res.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.django_db
@override_settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="")
def test_google_unconfigured_returns_503(api_client: APIClient) -> None:
    s_res = api_client.get("/api/v1/auth/google/start")
    assert s_res.status_code == 503
    assert s_res.json()["error"]["code"] == "SERVICE_UNAVAILABLE"

    cb_res = api_client.post(
        "/api/v1/auth/google",
        {"code": "c", "state": "s"},
        format="json",
    )
    assert cb_res.status_code == 503
    assert cb_res.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


@pytest.mark.django_db
@override_settings(
    GOOGLE_CLIENT_ID=TEST_GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET=TEST_GOOGLE_CLIENT_SECRET,
)
def test_google_upstream_errors_map_to_400_or_503_without_leaking_secrets_in_logs(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    secret_code = f"code-{secrets.token_urlsafe(12)}"

    # 4xx from token endpoint -> 400 VALIDATION_FAILED
    start1 = api_client.get("/api/v1/auth/google/start")
    state1 = start1.cookies[OAUTH_STATE_COOKIE].value
    _mock_google_transport(
        monkeypatch,
        lambda _req: httpx.Response(400, json={"error": "invalid_grant"}),
    )
    api_client.cookies[OAUTH_STATE_COOKIE] = state1
    res_4xx = api_client.post(
        "/api/v1/auth/google",
        {"code": secret_code, "state": state1},
        format="json",
    )
    assert res_4xx.status_code == 400
    assert res_4xx.json()["error"]["code"] == "VALIDATION_FAILED"

    # 5xx / network error from token endpoint -> 503 SERVICE_UNAVAILABLE
    start2 = api_client.get("/api/v1/auth/google/start")
    state2 = start2.cookies[OAUTH_STATE_COOKIE].value
    _mock_google_transport(
        monkeypatch,
        lambda _req: httpx.Response(502, text="bad gateway"),
    )
    api_client.cookies[OAUTH_STATE_COOKIE] = state2
    res_5xx = api_client.post(
        "/api/v1/auth/google",
        {"code": secret_code, "state": state2},
        format="json",
    )
    assert res_5xx.status_code == 503
    assert res_5xx.json()["error"]["code"] == "SERVICE_UNAVAILABLE"

    joined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert TEST_GOOGLE_CLIENT_SECRET not in joined_logs
    assert secret_code not in joined_logs

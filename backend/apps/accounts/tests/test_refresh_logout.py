from __future__ import annotations

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.accounts import sessions
from apps.accounts.models import User
from apps.accounts.web import REFRESH_COOKIE

VALID_PW = "CampusPass123"


def _allowed_origin() -> str:
    return settings.DOMAIN


@pytest.mark.django_db
def test_refresh_rotates_cookie_and_honors_10s_grace_window(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    User.objects.create_user(email="rot@example.com", password=VALID_PW, nickname="rotuser")
    login_res = api_client.post(
        "/api/v1/auth/login",
        {"email": "rot@example.com", "password": VALID_PW},
        format="json",
    )
    assert login_res.status_code == 200
    first_cookie = login_res.cookies[REFRESH_COOKIE].value

    # First refresh rotates refresh token at t=1000.
    monkeypatch.setattr(sessions.time, "time", lambda: 1000.0)
    r1 = api_client.post(
        "/api/v1/auth/token/refresh",
        HTTP_ORIGIN=_allowed_origin(),
    )
    assert r1.status_code == 200
    second_cookie = r1.cookies[REFRESH_COOKIE].value
    assert second_cookie != first_cookie
    assert r1.json()["data"]["access_token"].count(".") == 2

    # Replay the previous cookie within the 10s grace window (t=1005) -> access only, no cookie.
    monkeypatch.setattr(sessions.time, "time", lambda: 1005.0)
    api_client.cookies[REFRESH_COOKIE] = first_cookie
    grace = api_client.post(
        "/api/v1/auth/token/refresh",
        HTTP_ORIGIN=_allowed_origin(),
    )
    assert grace.status_code == 200
    assert grace.json()["data"]["access_token"].count(".") == 2
    assert REFRESH_COOKIE not in grace.cookies

    # The rotated second cookie still works normally.
    monkeypatch.setattr(sessions.time, "time", lambda: 1006.0)
    api_client.cookies[REFRESH_COOKIE] = second_cookie
    r2 = api_client.post(
        "/api/v1/auth/token/refresh",
        HTTP_ORIGIN=_allowed_origin(),
    )
    assert r2.status_code == 200
    assert REFRESH_COOKIE in r2.cookies


@pytest.mark.django_db
def test_refresh_reuse_outside_grace_revokes_all_user_sessions_and_clears_cookie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    User.objects.create_user(email="reuse@example.com", password=VALID_PW, nickname="reuseuser")

    client_a = APIClient()
    client_b = APIClient()

    login_a = client_a.post(
        "/api/v1/auth/login",
        {"email": "reuse@example.com", "password": VALID_PW},
        format="json",
    )
    login_b = client_b.post(
        "/api/v1/auth/login",
        {"email": "reuse@example.com", "password": VALID_PW},
        format="json",
    )
    old_cookie_a = login_a.cookies[REFRESH_COOKIE].value
    cookie_b = login_b.cookies[REFRESH_COOKIE].value

    # Legitimate rotation on device A at t=2000.
    monkeypatch.setattr(sessions.time, "time", lambda: 2000.0)
    rot_a = client_a.post(
        "/api/v1/auth/token/refresh",
        HTTP_ORIGIN=_allowed_origin(),
    )
    assert rot_a.status_code == 200
    new_cookie_a = rot_a.cookies[REFRESH_COOKIE].value

    # Stolen old cookie replayed outside 10s grace (t=2015) -> 401 + clear + revoke all sessions.
    monkeypatch.setattr(sessions.time, "time", lambda: 2015.0)
    client_a.cookies[REFRESH_COOKIE] = old_cookie_a
    reused = client_a.post(
        "/api/v1/auth/token/refresh",
        HTTP_ORIGIN=_allowed_origin(),
    )
    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "AUTH_REQUIRED"
    assert reused.cookies[REFRESH_COOKIE].value == ""
    assert reused.cookies[REFRESH_COOKIE]["max-age"] == 0

    # Both device A's rotated session and device B's independent session are now revoked.
    client_a.cookies[REFRESH_COOKIE] = new_cookie_a
    res_a = client_a.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert res_a.status_code == 401

    client_b.cookies[REFRESH_COOKIE] = cookie_b
    res_b = client_b.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert res_b.status_code == 401


@pytest.mark.django_db
def test_refresh_and_logout_enforce_origin_check(api_client: APIClient) -> None:
    for path in ("/api/v1/auth/token/refresh", "/api/v1/auth/logout"):
        missing = api_client.post(path)
        assert missing.status_code == 403
        assert missing.json()["error"]["code"] == "FORBIDDEN"

        evil = api_client.post(path, HTTP_ORIGIN="https://evil.example")
        assert evil.status_code == 403
        assert evil.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.django_db
def test_refresh_without_cookie_or_invalid_cookie_returns_401_and_deletes_cookie(
    api_client: APIClient,
) -> None:
    empty = api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert empty.status_code == 401
    assert empty.cookies[REFRESH_COOKIE].value == ""
    assert empty.cookies[REFRESH_COOKIE]["max-age"] == 0

    api_client.cookies[REFRESH_COOKIE] = "invalid.refreshvalue"
    bad = api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert bad.status_code == 401
    assert bad.cookies[REFRESH_COOKIE].value == ""
    assert bad.cookies[REFRESH_COOKIE]["max-age"] == 0


@pytest.mark.django_db
def test_logout_is_idempotent_204_and_revokes_session(api_client: APIClient) -> None:
    User.objects.create_user(email="out@example.com", password=VALID_PW, nickname="outuser")
    login_res = api_client.post(
        "/api/v1/auth/login",
        {"email": "out@example.com", "password": VALID_PW},
        format="json",
    )
    saved_cookie = login_res.cookies[REFRESH_COOKIE].value

    first = api_client.post("/api/v1/auth/logout", HTTP_ORIGIN=_allowed_origin())
    assert first.status_code == 204
    assert first.content == b""
    assert first.cookies[REFRESH_COOKIE].value == ""

    # Second logout without valid cookie is still 204 (idempotent).
    second = api_client.post("/api/v1/auth/logout", HTTP_ORIGIN=_allowed_origin())
    assert second.status_code == 204

    # Revoked refresh cookie can no longer mint tokens.
    api_client.cookies[REFRESH_COOKIE] = saved_cookie
    after = api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert after.status_code == 401

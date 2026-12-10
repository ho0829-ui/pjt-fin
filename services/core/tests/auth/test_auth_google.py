"""Google OAuth (Authorization Code + PKCE S256 + state cookie) against an in-process fake
Google (httpx.MockTransport). Nothing here talks to Google."""

import logging
from http.cookies import SimpleCookie
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from tests.auth.conftest import (
    API,
    ORIGIN,
    WEB_ORIGIN,
    FakeGoogle,
    MemoryMailer,
    bearer,
    build_test_app,
    make_client,
    signup_user,
)

from campus_common import get_session_factory, get_settings
from campus_common.logging import JsonLogFormatter
from campus_common.models import OAuthAccount, User
from campus_common.redis import auth_oauth_key, get_redis

DONE_URL = f"{WEB_ORIGIN}/auth/google/done"
FAILED_URL = f"{DONE_URL}?error=AUTH_REQUIRED"


def _cookies(response: httpx.Response) -> dict[str, SimpleCookie]:
    found: dict[str, SimpleCookie] = {}
    for raw in response.headers.get_list("set-cookie"):
        cookie = SimpleCookie()
        cookie.load(raw)
        for name in cookie:
            found[name] = cookie
    return found


async def _start(client: httpx.AsyncClient) -> tuple[str, str]:
    response = await client.get(f"{API}/auth/google/start")
    assert response.status_code == 302
    state_cookie = _cookies(response)["oauth_state"]["oauth_state"]
    assert state_cookie["httponly"] is True
    assert state_cookie["path"] == "/api/v1/auth/google"
    assert state_cookie["samesite"].lower() == "lax"
    assert int(state_cookie["max-age"]) == 600
    return response.headers["location"], state_cookie.value


async def _google_login(
    client: httpx.AsyncClient,
    fake_google: FakeGoogle,
) -> httpx.Response:
    location, _ = await _start(client)
    code, state = fake_google.authorize(location)
    return await client.get(f"{API}/auth/google/callback", params={"code": code, "state": state})


async def test_google_login_sets_only_refresh_cookie_and_redirects_without_tokens(
    client: httpx.AsyncClient,
    fake_google: FakeGoogle,
) -> None:
    location, state = await _start(client)
    query = urlsplit(location).query
    assert "code_challenge=" in query and "code_challenge_method=S256" in query
    assert f"state={state}" in query
    verifier = await get_redis().get(auth_oauth_key(state))
    assert verifier and verifier not in location  # the verifier never leaves the server

    code, returned_state = fake_google.authorize(location)
    callback = await client.get(
        f"{API}/auth/google/callback", params={"code": code, "state": returned_state}
    )
    assert callback.status_code == 302
    assert callback.headers["location"] == DONE_URL  # no token in the URL
    cookies = _cookies(callback)
    assert "refresh_token" in cookies
    refresh_value = cookies["refresh_token"]["refresh_token"].value
    assert refresh_value not in callback.headers["location"]
    assert int(cookies["oauth_state"]["oauth_state"]["max-age"]) == 0
    assert callback.content == b""
    assert await get_redis().exists(auth_oauth_key(state)) == 0

    # S06: the frontend trades the cookie for an access token.
    session = await client.post(f"{API}/auth/refresh", headers=ORIGIN)
    assert session.status_code == 200
    user = session.json()["data"]["user"]
    assert user["auth_provider"] == "google"
    assert user["email"] == fake_google.profile["email"]
    assert user["email_verified"] is True
    assert user["nickname"] == "Google연구원"

    me = await client.get(f"{API}/me", headers=bearer(session.json()["data"]["access_token"]))
    assert me.status_code == 200

    # Second login with the same Google account reuses the same user.
    again = await _google_login(client, fake_google)
    assert again.headers["location"] == DONE_URL
    async with get_session_factory()() as db:
        accounts = await db.scalar(
            select(func.count())
            .select_from(OAuthAccount)
            .where(OAuthAccount.provider_user_id == fake_google.profile["sub"])
        )
    assert accounts == 1


async def test_google_unverified_email_creates_unverified_user(
    client: httpx.AsyncClient,
    fake_google: FakeGoogle,
) -> None:
    fake_google.profile["email_verified"] = False
    fake_google.profile["name"] = "!!!"
    response = await _google_login(client, fake_google)
    assert response.headers["location"] == DONE_URL
    session = await client.post(f"{API}/auth/refresh", headers=ORIGIN)
    user = session.json()["data"]["user"]
    assert user["email_verified"] is False
    assert user["nickname"].startswith("연구원")


async def test_google_and_local_accounts_with_same_email_stay_separate(
    client: httpx.AsyncClient,
    fake_google: FakeGoogle,
) -> None:
    email = f"same-{uuid4().hex[:8]}@example.com"
    local = await signup_user(client, email=email)
    fake_google.profile["email"] = email
    await _google_login(client, fake_google)
    session = await client.post(f"{API}/auth/refresh", headers=ORIGIN)
    google_user = session.json()["data"]["user"]
    assert google_user["id"] != local["user"]["id"]
    assert google_user["auth_provider"] == "google"
    async with get_session_factory()() as db:
        users = await db.scalar(
            select(func.count()).select_from(User).where(func.lower(User.email) == email)
        )
    assert users == 2


async def test_state_mismatch_missing_cookie_and_replay_fail(
    auth_app: FastAPI,
    fake_google: FakeGoogle,
) -> None:
    async with make_client(auth_app) as http:
        location, _ = await _start(http)
        code, state = fake_google.authorize(location)

        # Attacker-supplied state (login CSRF) -> mismatch with this browser's cookie.
        mismatch = await http.get(
            f"{API}/auth/google/callback", params={"code": code, "state": "attacker-state"}
        )
        assert mismatch.status_code == 302
        assert mismatch.headers["location"] == FAILED_URL
        assert "refresh_token" not in _cookies(mismatch)

    async with make_client(auth_app) as http:
        location, _ = await _start(http)
        code, state = fake_google.authorize(location)
        http.cookies.clear()  # a different browser: no oauth_state cookie
        no_cookie = await http.get(
            f"{API}/auth/google/callback", params={"code": code, "state": state}
        )
        assert no_cookie.headers["location"] == FAILED_URL
        assert "refresh_token" not in _cookies(no_cookie)

    async with make_client(auth_app) as http:
        location, state_cookie = await _start(http)
        code, state = fake_google.authorize(location)
        ok = await http.get(f"{API}/auth/google/callback", params={"code": code, "state": state})
        assert ok.headers["location"] == DONE_URL
        # Replaying the same callback (state consumed by GETDEL) fails.
        http.cookies.set("oauth_state", state_cookie, domain="web.test", path="/api/v1/auth/google")
        replay = await http.get(
            f"{API}/auth/google/callback", params={"code": code, "state": state}
        )
        assert replay.headers["location"] == FAILED_URL

    async with make_client(auth_app) as http:
        denied = await http.get(f"{API}/auth/google/callback", params={"error": "access_denied"})
        assert denied.headers["location"] == FAILED_URL


async def test_pkce_verifier_mismatch_fails(
    client: httpx.AsyncClient,
    fake_google: FakeGoogle,
) -> None:
    location, state = await _start(client)
    code, returned_state = fake_google.authorize(location)
    # Tamper with the stored verifier: the fake Google rejects S256(verifier) != challenge.
    await get_redis().set(auth_oauth_key(state), "x" * 64, ex=600)
    response = await client.get(
        f"{API}/auth/google/callback", params={"code": code, "state": returned_state}
    )
    assert response.headers["location"] == FAILED_URL
    assert "refresh_token" not in _cookies(response)
    assert fake_google.token_calls == 1


async def test_google_not_configured_redirects_to_error(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "")
    get_settings.cache_clear()
    response = await client.get(f"{API}/auth/google/start")
    assert response.status_code == 302
    assert response.headers["location"] == FAILED_URL
    assert "oauth_state" not in _cookies(response)


async def test_callback_code_and_state_never_reach_logs(
    auth_env: None,
    mailer: MemoryMailer,
    fake_google: FakeGoogle,
) -> None:
    records: list[str] = []
    formatter = JsonLogFormatter("core-test")

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(formatter.format(record))

    app = build_test_app("test", mailer, fake_google)  # create_app resets logging first
    handler = Collect(level=logging.DEBUG)
    root = logging.getLogger()
    root.addHandler(handler)
    previous_level = root.level
    root.setLevel(logging.DEBUG)
    try:
        async with make_client(app) as http:
            location, _ = await _start(http)
            code, state = fake_google.authorize(location)
            # httpx's own client log line includes the URL; silence it, it is test-side only.
            logging.getLogger("httpx").setLevel(logging.WARNING)
            response = await http.get(
                f"{API}/auth/google/callback", params={"code": code, "state": state}
            )
            refresh = _cookies(response)["refresh_token"]["refresh_token"].value
    finally:
        root.removeHandler(handler)
        root.setLevel(previous_level)
        logging.getLogger("httpx").setLevel(logging.NOTSET)

    joined = "\n".join(records)
    assert "/api/v1/auth/google/callback" in joined
    for secret in (code, state, refresh):
        assert secret not in joined


async def test_deleted_google_user_signs_up_again_as_new_user(
    client: httpx.AsyncClient,
    fake_google: FakeGoogle,
) -> None:
    await _google_login(client, fake_google)
    first = (await client.post(f"{API}/auth/refresh", headers=ORIGIN)).json()["data"]
    deleted = await client.delete(f"{API}/me", headers=bearer(first["access_token"]))
    assert deleted.status_code == 204

    client.cookies.clear()
    await _google_login(client, fake_google)
    second = (await client.post(f"{API}/auth/refresh", headers=ORIGIN)).json()["data"]
    assert second["user"]["id"] != first["user"]["id"]

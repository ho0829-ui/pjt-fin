"""Local account flows: signup, email verification, login/lock, refresh rotation, logout,
password reset — with the security checks from the F-AUTH task (§2)."""

import logging
import os
from http.cookies import SimpleCookie
from uuid import uuid4

import asyncpg
import httpx
import jwt
import pytest
from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy.engine import make_url
from tests.auth.conftest import (
    API,
    ORIGIN,
    STRONG_PASSWORD,
    TEST_JWT_SECRET,
    WEB_ORIGIN,
    MemoryMailer,
    bearer,
    make_client,
    signup_user,
    use_refresh_cookie,
)

from app.security import sessions
from campus_common.logging import JsonLogFormatter
from campus_common.redis import (
    AUTH_FAIL_TTL_SEC,
    auth_fail_key,
    auth_refresh_key,
    auth_sessions_key,
    auth_verify_key,
    get_redis,
)


def _set_cookie(response: httpx.Response, name: str = "refresh_token") -> SimpleCookie | None:
    for raw in response.headers.get_list("set-cookie"):
        cookie = SimpleCookie()
        cookie.load(raw)
        if name in cookie:
            return cookie
    return None


async def _post_with_refresh(
    client: httpx.AsyncClient, endpoint: str, token: str | None
) -> httpx.Response:
    use_refresh_cookie(client, token)
    return await client.post(f"{API}/auth/{endpoint}", headers=ORIGIN)


def _without_trace(body: dict) -> dict:
    if "error" in body:
        body = {**body, "error": {**body["error"], "trace_id": "-"}}
    return body


# --- signup / verification ------------------------------------------------------------------


async def test_signup_logs_in_sets_safe_cookie_and_sends_fragment_link(
    client: httpx.AsyncClient,
    mailer: MemoryMailer,
) -> None:
    email = f"Signup-{uuid4().hex[:8]}@Example.com"
    response = await client.post(
        f"{API}/auth/signup",
        json={"email": email, "password": STRONG_PASSWORD, "nickname": "  신입_01 "},
    )
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    data = response.json()["data"]
    assert data["token_type"] == "Bearer"
    assert data["expires_in"] == 900
    assert data["user"]["email"] == email.lower()
    assert data["user"]["nickname"] == "신입_01"
    assert data["user"]["email_verified"] is False
    assert data["user"]["auth_provider"] == "local"
    assert data["user"]["role"] == "researcher"

    claims = jwt.decode(data["access_token"], TEST_JWT_SECRET, algorithms=["HS256"])
    assert set(claims) == {"sub", "iat", "exp", "type"}
    assert claims["type"] == "access"
    assert claims["sub"] == str(data["user"]["id"])

    cookie = _set_cookie(response)
    assert cookie is not None
    morsel = cookie["refresh_token"]
    assert morsel["httponly"] is True
    assert morsel["path"] == "/api/v1/auth"
    assert morsel["samesite"].lower() == "lax"
    assert int(morsel["max-age"]) == 14 * 24 * 3600
    # The refresh token never appears in the body.
    assert morsel.value not in response.text

    assert len(mailer.sent) == 1
    mail = mailer.sent[0]
    assert mail.to == email.lower()
    token = mailer.last_token()
    assert f"{WEB_ORIGIN}/auth/verify-email#token={token}" in mail.text
    assert "?token=" not in mail.text
    # Only the digest is stored in Redis.
    assert await get_redis().get(f"auth:verify:{token}") is None
    assert await get_redis().get(auth_verify_key(token)) == str(data["user"]["id"])


async def test_signup_rejects_taken_email_case_insensitive(client: httpx.AsyncClient) -> None:
    email = f"taken-{uuid4().hex[:8]}@example.com"
    await signup_user(client, email=email)
    response = await client.post(
        f"{API}/auth/signup",
        json={"email": email.upper(), "password": STRONG_PASSWORD, "nickname": "다른사람"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_TAKEN"


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"password": "short1"}, "password"),
        ({"password": "onlyletters"}, "password"),
        ({"password": "1234567890"}, "password"),
        ({"nickname": "a"}, "nickname"),
        ({"nickname": "관리자"}, "nickname"),
        ({"nickname": "Admin_01"}, "nickname"),
        ({"nickname": "hello world"}, "nickname"),
        ({"nickname": "열세글자가넘는긴닉네임이에요"}, "nickname"),
        ({"email": "not-an-email"}, "email"),
    ],
)
async def test_signup_validation(client: httpx.AsyncClient, payload: dict, field: str) -> None:
    body = {
        "email": f"v-{uuid4().hex[:8]}@example.com",
        "password": STRONG_PASSWORD,
        "nickname": "검증용",
        **payload,
    }
    response = await client.post(f"{API}/auth/signup", json=body)
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert any(field in err["loc"] for err in error["details"]["errors"])
    assert STRONG_PASSWORD not in response.text


async def test_verify_email_is_one_time(client: httpx.AsyncClient, mailer: MemoryMailer) -> None:
    session = await signup_user(client)
    token = mailer.last_token()

    response = await client.post(f"{API}/auth/verify-email", json={"token": token})
    assert response.status_code == 200
    assert response.json()["data"]["user"]["email_verified"] is True

    me = await client.get(f"{API}/me", headers=bearer(session["access_token"]))
    assert me.json()["data"]["email_verified"] is True

    reused = await client.post(f"{API}/auth/verify-email", json={"token": token})
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "VALIDATION_FAILED"
    assert reused.json()["error"]["details"]["errors"][0]["loc"] == ["body", "token"]

    bogus = await client.post(f"{API}/auth/verify-email", json={"token": "nope"})
    assert bogus.status_code == 400


async def test_resend_same_response_whatever_the_account_state(
    auth_app: FastAPI,
    mailer: MemoryMailer,
) -> None:
    async with make_client(auth_app) as setup:
        unverified = f"unv-{uuid4().hex[:8]}@example.com"
        verified = f"ver-{uuid4().hex[:8]}@example.com"
        await signup_user(setup, email=unverified)
        await signup_user(setup, email=verified)
        verify_token = mailer.last_token()
        assert (
            await setup.post(f"{API}/auth/verify-email", json={"token": verify_token})
        ).status_code == 200
    mailer.sent.clear()

    bodies = []
    for email in (unverified, verified, f"ghost-{uuid4().hex[:8]}@example.com"):
        async with make_client(auth_app) as http:
            response = await http.post(f"{API}/auth/verify-email/resend", json={"email": email})
        assert response.status_code == 202
        bodies.append(_without_trace(response.json()))
    assert bodies[0] == bodies[1] == bodies[2] == {"data": {"accepted": True}}
    # Only the unverified account actually received a mail.
    assert [mail.to for mail in mailer.sent] == [unverified]

    # Per-address limit applies to unknown addresses too (no existence oracle).
    for email in (unverified, f"ghost2-{uuid4().hex[:8]}@example.com"):
        async with make_client(auth_app) as http:
            first = await http.post(f"{API}/auth/verify-email/resend", json={"email": email})
        async with make_client(auth_app) as http:
            second = await http.post(f"{API}/auth/verify-email/resend", json={"email": email})
        assert first.status_code in {202, 429}
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "RATE_LIMITED"
        assert int(second.headers["retry-after"]) >= 1
        assert second.headers["x-ratelimit-remaining"] == "0"


# --- login / lock ---------------------------------------------------------------------------


async def test_login_unverified_allowed_and_unknown_or_wrong_look_the_same(
    auth_app: FastAPI,
) -> None:
    email = f"login-{uuid4().hex[:8]}@example.com"
    async with make_client(auth_app) as http:
        await signup_user(http, email=email)

        ok = await http.post(
            f"{API}/auth/login", json={"email": email.upper(), "password": STRONG_PASSWORD}
        )
        assert ok.status_code == 200
        assert ok.json()["data"]["user"]["email_verified"] is False
        assert "x-ratelimit-remaining" in ok.headers

        wrong = await http.post(f"{API}/auth/login", json={"email": email, "password": "wrong999"})
        unknown = await http.post(
            f"{API}/auth/login",
            json={"email": f"nobody-{uuid4().hex[:8]}@example.com", "password": "wrong999"},
        )
    assert wrong.status_code == unknown.status_code == 401
    assert _without_trace(wrong.json()) == _without_trace(unknown.json())
    assert wrong.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"
    assert _set_cookie(wrong) is None


async def test_login_locks_after_five_failures_even_for_unknown_email(
    auth_app: FastAPI,
) -> None:
    email = f"lock-{uuid4().hex[:8]}@example.com"
    ghost = f"ghost-{uuid4().hex[:8]}@example.com"
    async with make_client(auth_app) as http:
        await signup_user(http, email=email)
        for target in (email, ghost):
            codes = []
            for _ in range(5):
                response = await http.post(
                    f"{API}/auth/login", json={"email": target, "password": "badpass1"}
                )
                codes.append(response.status_code)
            assert codes == [401, 401, 401, 401, 423]
            locked = response.json()["error"]
            assert locked["code"] == "ACCOUNT_LOCKED"
            assert locked["details"]["retry_after_sec"] == AUTH_FAIL_TTL_SEC
            assert response.headers["retry-after"] == str(AUTH_FAIL_TTL_SEC)

        # Correct password is still refused while locked.
        still = await http.post(
            f"{API}/auth/login", json={"email": email, "password": STRONG_PASSWORD}
        )
        assert still.status_code == 423
        assert 0 < await get_redis().ttl(auth_fail_key(email)) <= AUTH_FAIL_TTL_SEC

        # Unlocked (TTL gone) -> login works and clears the counter.
        await get_redis().delete(auth_fail_key(email))
        ok = await http.post(
            f"{API}/auth/login", json={"email": email, "password": STRONG_PASSWORD}
        )
        assert ok.status_code == 200


async def test_login_rate_limited_per_ip(auth_app: FastAPI) -> None:
    async with make_client(auth_app, client_ip="10.250.0.1") as http:
        statuses = []
        for index in range(31):
            response = await http.post(
                f"{API}/auth/login",
                json={"email": f"rl-{index}-{uuid4().hex[:6]}@example.com", "password": "x1"},
            )
            statuses.append(response.status_code)
    assert statuses[:30] == [401] * 30
    assert statuses[30] == 429
    assert response.json()["error"]["code"] == "RATE_LIMITED"


# --- refresh / logout -----------------------------------------------------------------------


async def test_refresh_rotates_and_reuse_revokes_the_session(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = await signup_user(client)
    first_refresh = client.cookies.get("refresh_token")
    assert first_refresh

    rotated = await client.post(f"{API}/auth/refresh", headers=ORIGIN)
    assert rotated.status_code == 200
    assert rotated.headers["cache-control"] == "no-store"
    second_refresh = client.cookies.get("refresh_token")
    assert second_refresh and second_refresh != first_refresh
    assert rotated.json()["data"]["user"]["id"] == session["user"]["id"]

    # Within the grace window the previous token gets an access token but no new cookie.
    grace = await _post_with_refresh(client, "refresh", first_refresh)
    assert grace.status_code == 200
    assert _set_cookie(grace) is None

    # After the grace window, presenting the old token again is reuse -> whole session revoked.
    monkeypatch.setattr(sessions, "REUSE_GRACE_SEC", -1.0)
    client.cookies.clear()
    reuse = await _post_with_refresh(client, "refresh", first_refresh)
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "AUTH_REQUIRED"
    cleared = _set_cookie(reuse)
    assert cleared is not None and int(cleared["refresh_token"]["max-age"]) == 0

    # The legitimate newest token died with the session.
    after = await _post_with_refresh(client, "refresh", second_refresh)
    assert after.status_code == 401
    sid = jwt.decode(second_refresh, TEST_JWT_SECRET, algorithms=["HS256"])["sid"]
    assert await get_redis().exists(auth_refresh_key(sid)) == 0


async def test_refresh_requires_same_origin_and_cookie(client: httpx.AsyncClient) -> None:
    await signup_user(client)
    no_origin = await client.post(f"{API}/auth/refresh")
    assert no_origin.status_code == 403
    assert no_origin.json()["error"]["code"] == "FORBIDDEN"
    evil = await client.post(f"{API}/auth/refresh", headers={"Origin": "http://evil.test"})
    assert evil.status_code == 403
    null_origin = await client.post(f"{API}/auth/refresh", headers={"Origin": "null"})
    assert null_origin.status_code == 403
    by_referer = await client.post(
        f"{API}/auth/refresh", headers={"Referer": f"{WEB_ORIGIN}/campus"}
    )
    assert by_referer.status_code == 200

    client.cookies.clear()
    missing = await client.post(f"{API}/auth/refresh", headers=ORIGIN)
    assert missing.status_code == 401
    forged = await _post_with_refresh(client, "refresh", "forged.jwt.value")
    assert forged.status_code == 401


async def test_refresh_token_is_not_an_access_token(client: httpx.AsyncClient) -> None:
    await signup_user(client)
    refresh_token = client.cookies.get("refresh_token")
    response = await client.get(f"{API}/me", headers=bearer(refresh_token))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


async def test_logout_revokes_session_without_bearer_and_is_idempotent(
    client: httpx.AsyncClient,
) -> None:
    session = await signup_user(client)
    old_refresh = client.cookies.get("refresh_token")
    sid = jwt.decode(old_refresh, TEST_JWT_SECRET, algorithms=["HS256"])["sid"]
    user_id = session["user"]["id"]
    assert await get_redis().sismember(auth_sessions_key(user_id), sid)

    forbidden = await client.post(f"{API}/auth/logout", headers={"Origin": "http://evil.test"})
    assert forbidden.status_code == 403

    response = await client.post(f"{API}/auth/logout", headers=ORIGIN)
    assert response.status_code == 204
    assert response.content == b""
    cleared = _set_cookie(response)
    assert cleared is not None and int(cleared["refresh_token"]["max-age"]) == 0
    assert await get_redis().exists(auth_refresh_key(sid)) == 0
    assert not await get_redis().sismember(auth_sessions_key(user_id), sid)

    rejected = await _post_with_refresh(client, "refresh", old_refresh)
    assert rejected.status_code == 401

    client.cookies.clear()
    again = await client.post(f"{API}/auth/logout", headers=ORIGIN)
    assert again.status_code == 204
    garbage = await _post_with_refresh(client, "logout", "garbage")
    assert garbage.status_code == 204


async def test_login_from_same_browser_drops_previous_session(client: httpx.AsyncClient) -> None:
    email = f"relogin-{uuid4().hex[:8]}@example.com"
    await signup_user(client, email=email)
    old_refresh = client.cookies.get("refresh_token")
    old_sid = jwt.decode(old_refresh, TEST_JWT_SECRET, algorithms=["HS256"])["sid"]
    response = await client.post(
        f"{API}/auth/login", json={"email": email, "password": STRONG_PASSWORD}
    )
    assert response.status_code == 200
    assert await get_redis().exists(auth_refresh_key(old_sid)) == 0


# --- password reset -------------------------------------------------------------------------


async def test_password_reset_flow(auth_app: FastAPI, mailer: MemoryMailer) -> None:
    email = f"reset-{uuid4().hex[:8]}@example.com"
    async with make_client(auth_app) as http:
        session = await signup_user(http, email=email)
        old_refresh = http.cookies.get("refresh_token")
        await get_redis().set(auth_fail_key(email), 3)
    mailer.sent.clear()

    bodies = []
    for target in (email, f"ghost-{uuid4().hex[:8]}@example.com"):
        async with make_client(auth_app) as http:
            response = await http.post(f"{API}/auth/password/forgot", json={"email": target})
        assert response.status_code == 202
        bodies.append(_without_trace(response.json()))
    assert bodies[0] == bodies[1] == {"data": {"accepted": True}}
    assert [mail.to for mail in mailer.sent] == [email]
    token = mailer.last_token()
    assert f"{WEB_ORIGIN}/auth/password#token={token}" in mailer.sent[-1].text

    async with make_client(auth_app) as http:
        weak = await http.post(
            f"{API}/auth/password/reset", json={"token": token, "new_password": "weak"}
        )
        assert weak.status_code == 400  # the token survives a rejected password
        new_password = "newpass2026"
        done = await http.post(
            f"{API}/auth/password/reset", json={"token": token, "new_password": new_password}
        )
        assert done.status_code == 200
        assert done.json()["data"] == {"reset": True}
        reused = await http.post(
            f"{API}/auth/password/reset", json={"token": token, "new_password": "another2026"}
        )
        assert reused.status_code == 400

        # Every old session is gone, the lock counter is cleared, mailbox proof verifies email.
        revoked = await _post_with_refresh(http, "refresh", old_refresh)
        assert revoked.status_code == 401
        assert await get_redis().get(auth_fail_key(email)) is None
        old = await http.post(
            f"{API}/auth/login", json={"email": email, "password": STRONG_PASSWORD}
        )
        assert old.status_code == 401
        new = await http.post(f"{API}/auth/login", json={"email": email, "password": new_password})
        assert new.status_code == 200
        assert new.json()["data"]["user"]["id"] == session["user"]["id"]
        assert new.json()["data"]["user"]["email_verified"] is True


# --- secrets never leak ---------------------------------------------------------------------


async def test_tokens_and_passwords_never_reach_logs_urls_or_bodies(
    auth_app: FastAPI,
    mailer: MemoryMailer,
) -> None:
    records: list[str] = []
    formatter = JsonLogFormatter("core-test")

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(formatter.format(record))

    handler = Collect(level=logging.DEBUG)
    root = logging.getLogger()
    root.addHandler(handler)
    previous_level = root.level
    root.setLevel(logging.DEBUG)
    secrets_seen: list[str] = [STRONG_PASSWORD]
    try:
        email = f"leak-{uuid4().hex[:8]}@example.com"
        async with make_client(auth_app) as http:
            session = await signup_user(http, email=email)
            secrets_seen += [session["access_token"], http.cookies.get("refresh_token")]
            verify_token = mailer.last_token()
            secrets_seen.append(verify_token)
            await http.post(f"{API}/auth/verify-email", json={"token": verify_token})
            login = await http.post(
                f"{API}/auth/login", json={"email": email, "password": STRONG_PASSWORD}
            )
            secrets_seen += [
                login.json()["data"]["access_token"],
                http.cookies.get("refresh_token"),
            ]
            refreshed = await http.post(f"{API}/auth/refresh", headers=ORIGIN)
            secrets_seen.append(refreshed.json()["data"]["access_token"])
            await http.post(f"{API}/auth/password/forgot", json={"email": email})
            reset_token = mailer.last_token()
            secrets_seen.append(reset_token)
            await http.post(
                f"{API}/auth/password/reset",
                json={"token": reset_token, "new_password": "rotated2026"},
            )
            secrets_seen.append("rotated2026")
            await http.post(f"{API}/auth/login", json={"email": email, "password": "wrongpw99"})
            secrets_seen.append("wrongpw99")
            await http.post(f"{API}/auth/logout", headers=ORIGIN)
    finally:
        root.removeHandler(handler)
        root.setLevel(previous_level)

    assert records, "expected auth logs"
    joined = "\n".join(records)
    for secret in secrets_seen:
        assert secret and secret not in joined
    # Access logs carry paths only.
    assert '"path": "/api/v1/auth/login"' in joined or "/api/v1/auth/login" in joined


async def test_background_resend_uses_test_database_and_test_redis(
    auth_app: FastAPI,
    mailer: MemoryMailer,
    auth_redis_url: str,
    dev_redis_url: str,
    dev_database_url: str,
) -> None:
    """Resend runs after the response with its own session/Redis client (not Depends):
    it must still read the temporary DB and write the test Redis DB, never the dev stores."""
    email = f"bg-{uuid4().hex[:8]}@example.com"
    async with make_client(auth_app) as http:
        await signup_user(http, email=email)
    mailer.sent.clear()

    async with make_client(auth_app) as http:
        response = await http.post(f"{API}/auth/verify-email/resend", json={"email": email})
    assert response.status_code == 202
    # The user exists only in the temporary DB, so a mail proves the lookup used it.
    assert [mail.to for mail in mailer.sent] == [email]
    token = mailer.last_token()
    assert await get_redis().get(auth_verify_key(token)) is not None

    assert os.environ["REDIS_URL"] == auth_redis_url != dev_redis_url
    dev_redis = Redis.from_url(dev_redis_url, decode_responses=True)
    try:
        assert await dev_redis.exists(auth_verify_key(token)) == 0
    finally:
        await dev_redis.aclose()

    dev_dsn = (
        make_url(dev_database_url)
        .set(drivername="postgresql")
        .render_as_string(hide_password=False)
    )
    conn = await asyncpg.connect(dev_dsn)
    try:
        found = await conn.fetchval("SELECT count(*) FROM users WHERE lower(email) = $1", email)
    finally:
        await conn.close()
    assert found == 0

    async with make_client(auth_app) as http:
        verified = await http.post(f"{API}/auth/verify-email", json={"token": token})
    assert verified.status_code == 200

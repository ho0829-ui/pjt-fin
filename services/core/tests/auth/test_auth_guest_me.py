"""Guest tokens, /auth/test-token registration, and /me (GET, PATCH, DELETE)."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from tests.auth.conftest import (
    API,
    ORIGIN,
    STRONG_PASSWORD,
    TEST_INTERNAL_TOKEN,
    FakeGoogle,
    MemoryMailer,
    bearer,
    build_test_app,
    make_client,
    signup_user,
    use_refresh_cookie,
)

from campus_common import get_settings
from campus_common.redis import GUEST_TTL_SEC, auth_sessions_key, get_redis, guest_key

CORE_DIR = Path(__file__).resolve().parents[2]

# --- guest ----------------------------------------------------------------------------------


async def test_guest_token_issued_with_three_hour_session(client: httpx.AsyncClient) -> None:
    response = await client.post(f"{API}/auth/guest", json={"nickname": " 골든벨_7 "})
    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    data = response.json()["data"]
    assert data["nickname"] == "골든벨_7"
    UUID(data["guest_id"])
    expires_at = datetime.fromisoformat(data["expires_at"])
    remaining = (expires_at - datetime.now(UTC)).total_seconds()
    assert GUEST_TTL_SEC - 60 < remaining <= GUEST_TTL_SEC

    stored = await get_redis().hgetall(guest_key(data["guest_token"]))
    assert stored["guest_id"] == data["guest_id"]
    assert stored["nickname"] == "골든벨_7"
    assert 0 < await get_redis().ttl(guest_key(data["guest_token"])) <= GUEST_TTL_SEC


@pytest.mark.parametrize("nickname", ["", "x", "운영자", "씨발놈", "a" * 13, "<script>"])
async def test_guest_nickname_rules(client: httpx.AsyncClient, nickname: str) -> None:
    response = await client.post(f"{API}/auth/guest", json={"nickname": nickname})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_guest_rate_limit_is_configurable(
    auth_app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GUEST_RATE_LIMIT_PER_MIN", "2")
    get_settings.cache_clear()
    async with make_client(auth_app, client_ip="10.251.0.1") as http:
        codes = [
            (await http.post(f"{API}/auth/guest", json={"nickname": "관객"})).status_code
            for _ in range(3)
        ]
    assert codes == [201, 201, 429]

    monkeypatch.setenv("GUEST_RATE_LIMIT_PER_MIN", "0")  # 0 = unlimited (venue day)
    get_settings.cache_clear()
    async with make_client(auth_app, client_ip="10.251.0.1") as http:
        response = await http.post(f"{API}/auth/guest", json={"nickname": "관객"})
    assert response.status_code == 201


# --- /auth/test-token -------------------------------------------------------------------------


@pytest.mark.parametrize("env", ["local", "prod"])
async def test_test_token_not_registered_outside_test(
    auth_env: None,
    mailer: MemoryMailer,
    fake_google: FakeGoogle,
    env: str,
) -> None:
    app = build_test_app(env, mailer, fake_google)
    async with make_client(app) as http:
        response = await http.post(
            f"{API}/auth/test-token",
            json={"count": 1},
            headers={"X-Internal-Token": TEST_INTERNAL_TOKEN},
        )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert "/api/v1/auth/test-token" not in app.openapi()["paths"]


def test_main_app_registers_test_token_only_for_env_test() -> None:
    """Import app.main in fresh interpreters: prod has no route, test has it."""
    script = (
        "import json, app.main as m; "
        "print(json.dumps('/api/v1/auth/test-token' in m.app.openapi()['paths']))"
    )
    results = {}
    for env in ("prod", "test"):
        completed = subprocess.run(
            [sys.executable, "-c", script],
            cwd=CORE_DIR,
            env={**os.environ, "ENV": env},
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        results[env] = json.loads(completed.stdout.strip().splitlines()[-1])
    assert results == {"prod": False, "test": True}


async def test_test_token_requires_internal_token_and_issues_usable_tokens(
    client: httpx.AsyncClient,
) -> None:
    missing = await client.post(f"{API}/auth/test-token", json={"count": 2})
    assert missing.status_code == 403
    wrong = await client.post(
        f"{API}/auth/test-token", json={"count": 2}, headers={"X-Internal-Token": "nope"}
    )
    assert wrong.status_code == 403
    too_many = await client.post(
        f"{API}/auth/test-token",
        json={"count": 1001},
        headers={"X-Internal-Token": TEST_INTERNAL_TOKEN},
    )
    assert too_many.status_code == 400

    headers = {"X-Internal-Token": TEST_INTERNAL_TOKEN}
    first = await client.post(
        f"{API}/auth/test-token",
        json={"count": 3, "email_verified": True, "ttl_minutes": 60},
        headers=headers,
    )
    assert first.status_code == 200
    data = first.json()["data"]
    assert data["expires_in"] == 3600
    assert len(data["tokens"]) == 3
    me = await client.get(f"{API}/me", headers=bearer(data["tokens"][0]["access_token"]))
    assert me.status_code == 200
    assert me.json()["data"]["email_verified"] is True
    assert me.json()["data"]["nickname"] == "k6_0000"

    # Idempotent: the same load-test users are reused.
    again = await client.post(f"{API}/auth/test-token", json={"count": 3}, headers=headers)
    assert [t["user_id"] for t in again.json()["data"]["tokens"]] == [
        t["user_id"] for t in data["tokens"]
    ]
    # Load-test addresses (.invalid) cannot even be submitted to login, and their placeholder
    # hash never verifies (test_argon2id_hash_and_dummy_verify).
    login = await client.post(
        f"{API}/auth/login",
        json={"email": "k6-0001@loadtest.invalid", "password": "!load-test-account"},
    )
    assert login.status_code == 400


# --- /me ------------------------------------------------------------------------------------


async def test_me_requires_login(client: httpx.AsyncClient) -> None:
    response = await client.get(f"{API}/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


async def test_me_get_and_patch_nickname(client: httpx.AsyncClient) -> None:
    session = await signup_user(client, nickname="처음이름")
    headers = bearer(session["access_token"])
    me = await client.get(f"{API}/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["data"] == session["user"]

    patched = await client.patch(f"{API}/me", json={"nickname": "바꾼이름"}, headers=headers)
    assert patched.status_code == 200
    assert patched.json()["data"]["nickname"] == "바꾼이름"
    assert (await client.get(f"{API}/me", headers=headers)).json()["data"]["nickname"] == "바꾼이름"

    for bad in ("조교", "a", "공백 있음"):
        rejected = await client.patch(f"{API}/me", json={"nickname": bad}, headers=headers)
        assert rejected.status_code == 400
        assert rejected.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_delete_me_soft_deletes_and_revokes_everything(
    auth_app: FastAPI,
) -> None:
    email = f"bye-{uuid4().hex[:8]}@example.com"
    async with make_client(auth_app) as browser_a, make_client(auth_app) as browser_b:
        session = await signup_user(browser_a, email=email)
        login_b = await browser_b.post(
            f"{API}/auth/login", json={"email": email, "password": STRONG_PASSWORD}
        )
        assert login_b.status_code == 200
        refresh_a = browser_a.cookies.get("refresh_token")
        refresh_b = browser_b.cookies.get("refresh_token")
        user_id = session["user"]["id"]
        assert await get_redis().scard(auth_sessions_key(user_id)) == 2

        deleted = await browser_a.delete(f"{API}/me", headers=bearer(session["access_token"]))
        assert deleted.status_code == 204

        # Access token dies at once (common auth checks deleted_at per request).
        gone = await browser_a.get(f"{API}/me", headers=bearer(session["access_token"]))
        assert gone.status_code == 401
        # Every refresh session (both browsers) is revoked.
        for browser, token in ((browser_a, refresh_a), (browser_b, refresh_b)):
            use_refresh_cookie(browser, token)
            refreshed = await browser.post(f"{API}/auth/refresh", headers=ORIGIN)
            assert refreshed.status_code == 401
        assert await get_redis().exists(auth_sessions_key(user_id)) == 0

        # Old credentials fail; the same email can sign up again as a new account.
        old_login = await browser_b.post(
            f"{API}/auth/login", json={"email": email, "password": STRONG_PASSWORD}
        )
        assert old_login.status_code == 401
        again = await signup_user(browser_b, email=email)
        assert again["user"]["id"] != user_id

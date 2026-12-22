from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import redis
from django.conf import settings
from django.db import connection
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.web import REFRESH_COOKIE
from apps.common.redis import get_redis, rkey

VALID_PW = "CampusPass123"


def _allowed_origin() -> str:
    return settings.DOMAIN


@pytest.mark.django_db
def test_refresh_rotates_cookie_and_honors_10s_grace_window_using_redis_time(
    api_client: APIClient,
) -> None:
    User.objects.create_user(email="rot@example.com", password=VALID_PW, nickname="rotuser")
    login_res = api_client.post(
        "/api/v1/auth/login",
        {"email": "rot@example.com", "password": VALID_PW},
        format="json",
    )
    assert login_res.status_code == 200
    first_cookie = login_res.cookies[REFRESH_COOKIE].value

    # First refresh rotates refresh token using Redis server TIME (L10).
    r1 = api_client.post(
        "/api/v1/auth/token/refresh",
        HTTP_ORIGIN=_allowed_origin(),
    )
    assert r1.status_code == 200
    second_cookie = r1.cookies[REFRESH_COOKIE].value
    assert second_cookie != first_cookie
    assert r1.json()["data"]["access_token"].count(".") == 2

    # Replay the previous cookie immediately (within 10s grace) -> access only, no Set-Cookie.
    api_client.cookies[REFRESH_COOKIE] = first_cookie
    grace = api_client.post(
        "/api/v1/auth/token/refresh",
        HTTP_ORIGIN=_allowed_origin(),
    )
    assert grace.status_code == 200
    assert grace.json()["data"]["access_token"].count(".") == 2
    assert REFRESH_COOKIE not in grace.cookies

    # The rotated second cookie still works normally.
    api_client.cookies[REFRESH_COOKIE] = second_cookie
    r2 = api_client.post(
        "/api/v1/auth/token/refresh",
        HTTP_ORIGIN=_allowed_origin(),
    )
    assert r2.status_code == 200
    assert REFRESH_COOKIE in r2.cookies


@pytest.mark.django_db
def test_refresh_reuse_outside_grace_and_history_n3_revokes_all_sessions() -> None:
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
    cookie_0 = login_a.cookies[REFRESH_COOKIE].value
    cookie_b = login_b.cookies[REFRESH_COOKIE].value

    # Rotate twice (cookie_0 -> cookie_1 -> cookie_2) so cookie_0 is 2 steps old in prev_hashes.
    rot1 = client_a.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert rot1.status_code == 200
    rot2 = client_a.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert rot2.status_code == 200
    cookie_2 = rot2.cookies[REFRESH_COOKIE].value

    # Shift rotated_at back beyond 10s grace so Redis TIME sees outside-grace replay.
    sid = cookie_0.split(".")[0]
    get_redis().hset(rkey("auth", "refresh", sid), "rotated_at", "1")

    # Replaying cookie_0 (kept in N=3 prev_hashes) -> 401 + clear cookie + revoke ALL sessions.
    client_a.cookies[REFRESH_COOKIE] = cookie_0
    reused = client_a.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "AUTH_REQUIRED"
    assert reused.cookies[REFRESH_COOKIE].value == ""
    assert reused.cookies[REFRESH_COOKIE]["max-age"] == 0

    # Both device A's latest session and device B's independent session are revoked.
    client_a.cookies[REFRESH_COOKIE] = cookie_2
    assert (
        client_a.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin()).status_code
        == 401
    )

    client_b.cookies[REFRESH_COOKIE] = cookie_b
    assert (
        client_b.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin()).status_code
        == 401
    )


@pytest.mark.django_db
def test_forged_sid_only_refresh_and_logout_do_not_revoke_victim_sessions_l2() -> None:
    User.objects.create_user(email="victim@example.com", password=VALID_PW, nickname="victimusr")
    victim = APIClient()
    login_res = victim.post(
        "/api/v1/auth/login",
        {"email": "victim@example.com", "password": VALID_PW},
        format="json",
    )
    real_cookie = login_res.cookies[REFRESH_COOKIE].value
    sid = real_cookie.split(".")[0]
    forged_cookie = f"{sid}.completely_wrong_secret_value"

    # Forged secret on refresh -> 401 missing, does NOT delete victim's session.
    attacker = APIClient()
    attacker.cookies[REFRESH_COOKIE] = forged_cookie
    bad_ref = attacker.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert bad_ref.status_code == 401

    # Forged secret on logout -> 204 idempotent, does NOT delete victim's session.
    attacker.cookies[REFRESH_COOKIE] = forged_cookie
    bad_out = attacker.post("/api/v1/auth/logout", HTTP_ORIGIN=_allowed_origin())
    assert bad_out.status_code == 204

    # Victim's real refresh token still works cleanly.
    victim.cookies[REFRESH_COOKIE] = real_cookie
    ok_ref = victim.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert ok_ref.status_code == 200


@pytest.mark.django_db
def test_stale_sids_pruned_from_user_sessions_set_on_login_and_refresh_l9(
    api_client: APIClient,
) -> None:
    user = User.objects.create_user(
        email="prune@example.com", password=VALID_PW, nickname="pruneusr"
    )
    sessions_key = rkey("auth", "sessions", user.id)
    get_redis().sadd(sessions_key, "deadexpiredsid1", "deadexpiredsid2")

    login_res = api_client.post(
        "/api/v1/auth/login",
        {"email": "prune@example.com", "password": VALID_PW},
        format="json",
    )
    assert login_res.status_code == 200
    members = get_redis().smembers(sessions_key)
    assert "deadexpiredsid1" not in members
    assert "deadexpiredsid2" not in members
    assert len(members) == 1

    # Add another expired sid and verify refresh rotation prunes it too.
    get_redis().sadd(sessions_key, "deadexpiredsid3")
    rot = api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert rot.status_code == 200
    assert "deadexpiredsid3" not in get_redis().smembers(sessions_key)


@pytest.mark.django_db
def test_refresh_and_logout_strict_origin_variations_and_no_referer_fallback_l1(
    api_client: APIClient,
) -> None:
    User.objects.create_user(email="orig@example.com", password=VALID_PW, nickname="origusr")
    login_res = api_client.post(
        "/api/v1/auth/login",
        {"email": "orig@example.com", "password": VALID_PW},
        format="json",
    )
    cookie = login_res.cookies[REFRESH_COOKIE].value

    bad_headers_cases = [
        {},  # missing Origin
        {"HTTP_ORIGIN": ""},  # empty Origin
        {"HTTP_ORIGIN": "null"},  # literal null Origin
        {"HTTP_ORIGIN": "https://evil.example"},  # evil Origin
        {"HTTP_ORIGIN": "http://localhost:9999"},  # wrong port
        {"HTTP_ORIGIN": f"{_allowed_origin()}.evil.com"},  # suffix attack
        {"HTTP_REFERER": f"{_allowed_origin()}/dashboard"},  # Referer-only (no fallback, L1)
        {
            "HTTP_ORIGIN": "https://evil.example",
            "HTTP_REFERER": f"{_allowed_origin()}/dashboard",
        },  # Origin=evil + Referer=ok
    ]

    for path in ("/api/v1/auth/token/refresh", "/api/v1/auth/logout"):
        for headers in bad_headers_cases:
            api_client.cookies[REFRESH_COOKIE] = cookie
            res = api_client.post(path, **headers)
            assert res.status_code == 403, f"Expected 403 for {path} headers={headers}"
            assert res.json()["error"]["code"] == "FORBIDDEN"

    # Uppercase Origin with trailing slash is normalized and allowed.
    api_client.cookies[REFRESH_COOKIE] = cookie
    upper_ok = api_client.post(
        "/api/v1/auth/token/refresh",
        HTTP_ORIGIN=f"{_allowed_origin().upper()}/",
    )
    assert upper_ok.status_code == 200


@pytest.mark.django_db
@override_settings(AUTH_COOKIE_SECURE=True)
def test_refresh_failure_and_logout_clear_cookie_include_secure_flag_l13(
    api_client: APIClient,
) -> None:
    api_client.cookies[REFRESH_COOKIE] = "malformed-token"
    failed = api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert failed.status_code == 401
    assert failed.cookies[REFRESH_COOKIE].value == ""
    assert failed.cookies[REFRESH_COOKIE]["max-age"] == 0
    assert failed.cookies[REFRESH_COOKIE]["secure"] is True

    out = api_client.post("/api/v1/auth/logout", HTTP_ORIGIN=_allowed_origin())
    assert out.status_code == 204
    assert out.cookies[REFRESH_COOKIE].value == ""
    assert out.cookies[REFRESH_COOKIE]["max-age"] == 0
    assert out.cookies[REFRESH_COOKIE]["secure"] is True


@pytest.mark.django_db
def test_refresh_without_cookie_returns_401_without_set_cookie(api_client: APIClient) -> None:
    """A late 401 for a cookie-less request must not wipe a cookie set by a newer login."""
    res = api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())

    assert res.status_code == 401
    assert res.json()["error"]["code"] == "AUTH_REQUIRED"
    assert res["WWW-Authenticate"] == "Bearer"
    assert not res.cookies


@pytest.mark.django_db
@pytest.mark.parametrize(
    "presented",
    ["", "malformed-token", "0123456789abcdef.unknown_or_expired_session"],
    ids=["empty", "malformed", "unknown-session"],
)
def test_refresh_with_invalid_cookie_returns_401_and_clears_it(
    api_client: APIClient, presented: str
) -> None:
    api_client.cookies[REFRESH_COOKIE] = presented

    res = api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())

    assert res.status_code == 401
    assert res.json()["error"]["code"] == "AUTH_REQUIRED"
    assert res.cookies[REFRESH_COOKIE].value == ""
    assert res.cookies[REFRESH_COOKIE]["max-age"] == 0


@pytest.mark.django_db
def test_refresh_redis_outage_returns_503_without_deleting_cookie_m3(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _BrokenRedis:
        def eval(self, *_args: Any, **_kwargs: Any) -> Any:
            raise redis.exceptions.TimeoutError("Redis read timeout")

    monkeypatch.setattr("apps.accounts.sessions.get_redis", lambda: _BrokenRedis())
    api_client.cookies[REFRESH_COOKIE] = "abc123.secretvalue"

    res = api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert REFRESH_COOKIE not in res.cookies


@pytest.mark.django_db(transaction=True)
def test_concurrent_refresh_threads_rotate_atomically_once_and_grace_others() -> None:
    User.objects.create_user(email="conc@example.com", password=VALID_PW, nickname="concusr")
    seed_client = APIClient()
    login_res = seed_client.post(
        "/api/v1/auth/login",
        {"email": "conc@example.com", "password": VALID_PW},
        format="json",
    )
    shared_cookie = login_res.cookies[REFRESH_COOKIE].value

    def _call(_idx: int) -> tuple[int, bool]:
        try:
            client = APIClient()
            client.cookies[REFRESH_COOKIE] = shared_cookie
            res = client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
            return res.status_code, REFRESH_COOKIE in res.cookies
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(_call, range(12)))

    assert all(code == 200 for code, _ in results)
    rotated_count = sum(1 for _, has_cookie in results if has_cookie)
    grace_count = sum(1 for _, has_cookie in results if not has_cookie)
    assert rotated_count == 1
    assert grace_count == 11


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


def _login(client: APIClient, email: str) -> str:
    res = client.post("/api/v1/auth/login", {"email": email, "password": VALID_PW}, format="json")
    assert res.status_code == 200
    return res.cookies[REFRESH_COOKIE].value


def _rotate(client: APIClient) -> str:
    res = client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin())
    assert res.status_code == 200
    return res.cookies[REFRESH_COOKIE].value


def _refresh_status(cookie: str) -> int:
    client = APIClient()
    client.cookies[REFRESH_COOKIE] = cookie
    return client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=_allowed_origin()).status_code


def _expire_grace(cookie: str) -> None:
    key = rkey("auth", "refresh", cookie.split(".")[0])
    get_redis().hset(key, "rotated_at", "1")


def _submit(path: str, cookie: str) -> int:
    """Send logout/login/signup from a browser still holding `cookie`."""
    client = APIClient()
    client.cookies[REFRESH_COOKIE] = cookie
    bodies: dict[str, dict[str, str]] = {
        "logout": {},
        "login": {"email": "next@example.com", "password": VALID_PW},
        "signup": {"email": "fresh@example.com", "password": VALID_PW, "nickname": "freshusr"},
    }
    return client.post(
        f"/api/v1/auth/{path}", bodies[path], format="json", HTTP_ORIGIN=_allowed_origin()
    ).status_code


@pytest.mark.django_db
@pytest.mark.parametrize("rotations", [1, 3], ids=["previous", "oldest-kept"])
@pytest.mark.parametrize(("path", "expected"), [("logout", 204), ("login", 200), ("signup", 201)])
def test_rotated_token_past_grace_revokes_only_its_own_session(
    path: str, expected: int, rotations: int
) -> None:
    """The rotated cookie may arrive after logout; it must not bring the session back."""
    User.objects.create_user(email="late@example.com", password=VALID_PW, nickname="lateuser")
    User.objects.create_user(email="next@example.com", password=VALID_PW, nickname="nextuser")
    browser = APIClient()
    old_cookie = _login(browser, "late@example.com")
    other_device_cookie = _login(APIClient(), "late@example.com")
    for _ in range(rotations):
        late_cookie = _rotate(browser)
    _expire_grace(old_cookie)

    assert _submit(path, old_cookie) == expected

    assert _refresh_status(late_cookie) == 401
    assert _refresh_status(other_device_cookie) == 200


@pytest.mark.django_db
@pytest.mark.parametrize(("path", "expected"), [("logout", 204), ("login", 200), ("signup", 201)])
def test_forged_secret_revokes_nothing_after_rotation(path: str, expected: int) -> None:
    User.objects.create_user(email="late@example.com", password=VALID_PW, nickname="lateuser")
    User.objects.create_user(email="next@example.com", password=VALID_PW, nickname="nextuser")
    browser = APIClient()
    sid = _login(browser, "late@example.com").split(".")[0]
    current_cookie = _rotate(browser)
    _expire_grace(current_cookie)

    assert _submit(path, f"{sid}.completely_wrong_secret_value") == expected

    assert _refresh_status(current_cookie) == 200

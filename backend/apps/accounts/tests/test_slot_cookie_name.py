"""Regression: refresh cookie collision between local worktree slots on the same host.

Cookies are scoped by host, not port. Every local slot (`localhost:5173`, `localhost:5183`, …)
used the same `refresh_token` cookie, so logging in (or rotating) in another slot overwrote this
slot's cookie. The next refresh here presented a sid unknown to this slot's Redis → `MISSING`
→ 401, and that 401 cleared the shared cookie, logging the other slot out as well.
"""

from __future__ import annotations

import secrets

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.web import OAUTH_STATE_COOKIE, REFRESH_COOKIE, slot_cookie_name
from apps.common.redis import get_redis, rkey

VALID_PW = "CampusPass123"


def _other_slot_refresh_cookie_name() -> str:
    current = int(getattr(settings, "WORKTREE_SLOT", 0))
    return slot_cookie_name("refresh_token", current + 1)


def _foreign_refresh_token() -> str:
    """Token issued by another slot: its sid does not exist in this slot's Redis keyspace."""
    return f"{secrets.token_hex(16)}.{secrets.token_urlsafe(32)}"


def _login(client: APIClient, email: str) -> str:
    res = client.post(
        "/api/v1/auth/login",
        {"email": email, "password": VALID_PW},
        format="json",
    )
    assert res.status_code == 200
    return res.cookies[REFRESH_COOKIE].value


@pytest.mark.parametrize(
    ("slot", "expected"),
    [
        (0, "refresh_token"),
        ("0", "refresh_token"),
        (None, "refresh_token"),
        ("not-a-number", "refresh_token"),
        (-3, "refresh_token"),
        (1, "refresh_token_s1"),
        ("9", "refresh_token_s9"),
        (" 12 ", "refresh_token_s12"),
    ],
)
def test_slot_cookie_name_keeps_prod_name_for_slot_zero_and_suffixes_worktree_slots(
    slot: object, expected: str
) -> None:
    assert slot_cookie_name("refresh_token", slot) == expected


def test_cookie_names_follow_worktree_slot_setting() -> None:
    slot = getattr(settings, "WORKTREE_SLOT", 0)
    assert slot_cookie_name("refresh_token", slot) == REFRESH_COOKIE
    assert slot_cookie_name("oauth_state", slot) == OAUTH_STATE_COOKIE
    assert REFRESH_COOKIE != _other_slot_refresh_cookie_name()


@pytest.mark.django_db
def test_same_cookie_name_from_another_slot_is_missing_not_reuse(api_client: APIClient) -> None:
    """Root cause: a cookie overwritten by another slot is rejected as MISSING (no revocation)."""
    User.objects.create_user(email="slotmiss@example.com", password=VALID_PW, nickname="slotmiss")
    own_token = _login(api_client, "slotmiss@example.com")
    own_sid = own_token.split(".")[0]

    # Another slot on the same host writes a cookie with the SAME name (old behavior).
    api_client.cookies[REFRESH_COOKIE] = _foreign_refresh_token()
    res = api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=settings.DOMAIN)

    assert res.status_code == 401
    assert res.cookies[REFRESH_COOKIE].value == ""  # 401 clears the (shared) cookie
    # MISSING, not REUSED: this slot's own session was never revoked.
    assert get_redis().exists(rkey("auth", "refresh", own_sid)) == 1


@pytest.mark.django_db
def test_other_slot_cookie_on_same_host_does_not_log_this_slot_out(api_client: APIClient) -> None:
    """With per-slot names, repeated reloads keep working while another slot logs in alongside."""
    User.objects.create_user(email="slotkeep@example.com", password=VALID_PW, nickname="slotkeep")
    _login(api_client, "slotkeep@example.com")

    other_name = _other_slot_refresh_cookie_name()
    for _ in range(5):
        # Another slot logs in / rotates in between this slot's reloads.
        api_client.cookies[other_name] = _foreign_refresh_token()
        res = api_client.post("/api/v1/auth/token/refresh", HTTP_ORIGIN=settings.DOMAIN)
        assert res.status_code == 200
        assert res.cookies[REFRESH_COOKIE].value != ""
        # This slot never touches (or clears) the other slot's cookie.
        assert other_name not in res.cookies

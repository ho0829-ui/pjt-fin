from __future__ import annotations

import json
import smtplib
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from celery.exceptions import Retry
from django.conf import settings
from django.core import mail
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import SocialAccount, User
from apps.accounts.tasks import send_email_task
from apps.accounts.tests.conftest import extract_query_token
from apps.accounts.tokens import email_verification_token_generator
from apps.accounts.web import REFRESH_COOKIE
from apps.common.redis import get_redis, rkey
from apps.common.time import utc_now

VALID_PW = "CampusPass123"
NEW_PW = "NewCampusPass456"


@pytest.mark.django_db
def test_verify_email_succeeds_once_and_rejects_reuse(
    api_client: APIClient,
    django_capture_on_commit_callbacks: Any,
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        signup_res = api_client.post(
            "/api/v1/auth/signup",
            {"email": "verify@example.com", "password": VALID_PW, "nickname": "verifyuser"},
            format="json",
        )
    assert signup_res.status_code == 201
    token = extract_query_token(mail.outbox[0].body)

    ok = api_client.post("/api/v1/auth/verify-email", {"token": token}, format="json")
    assert ok.status_code == 200
    assert ok.json()["data"]["user"]["email_verified"] is True

    # Reuse fails with 400 VALIDATION_FAILED.
    reuse = api_client.post("/api/v1/auth/verify-email", {"token": token}, format="json")
    assert reuse.status_code == 400
    assert reuse.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.django_db
def test_verify_email_rejects_expired_token(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
    django_capture_on_commit_callbacks: Any,
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        api_client.post(
            "/api/v1/auth/signup",
            {"email": "expverify@example.com", "password": VALID_PW, "nickname": "expverify"},
            format="json",
        )
    token = extract_query_token(mail.outbox[0].body)

    # Advance generator clock past 24-hour verification window.
    future = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=25)
    monkeypatch.setattr(email_verification_token_generator, "_now", lambda: future)

    expired = api_client.post("/api/v1/auth/verify-email", {"token": token}, format="json")
    assert expired.status_code == 400
    assert expired.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.django_db
def test_verify_email_resend_always_202_and_enforces_email_and_ip_rate_limits(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
    django_capture_on_commit_callbacks: Any,
) -> None:
    User.objects.create_user(email="unv@example.com", password=VALID_PW, nickname="unvuser")
    verified_user = User.objects.create_user(
        email="ver@example.com",
        password=VALID_PW,
        nickname="veruser",
    )
    verified_user.email_verified_at = utc_now()
    verified_user.save(update_fields=["email_verified_at", "updated_at"])

    with django_capture_on_commit_callbacks(execute=True):
        # Unverified -> 202 + sends 1 email
        r_unv = api_client.post(
            "/api/v1/auth/verify-email/resend",
            {"email": "unv@example.com"},
            format="json",
        )
        # Already verified -> 202 + sends 0 email
        r_ver = api_client.post(
            "/api/v1/auth/verify-email/resend",
            {"email": "ver@example.com"},
            format="json",
        )
        # Nonexistent -> 202 + sends 0 email (no account enumeration)
        r_none = api_client.post(
            "/api/v1/auth/verify-email/resend",
            {"email": "missing@example.com"},
            format="json",
        )

    assert r_unv.status_code == 202
    assert r_ver.status_code == 202
    assert r_none.status_code == 202
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["unv@example.com"]

    # Same email within 1 minute -> 429
    r_same_email = api_client.post(
        "/api/v1/auth/verify-email/resend",
        {"email": "unv@example.com"},
        format="json",
    )
    assert r_same_email.status_code == 429
    assert r_same_email.json()["error"]["code"] == "RATE_LIMITED"

    # IP limit (5/min): we already sent 4 requests from 127.0.0.1 -> 5th OK, 6th 429.
    r5 = api_client.post(
        "/api/v1/auth/verify-email/resend",
        {"email": "another@example.com"},
        format="json",
    )
    assert r5.status_code == 202

    r6 = api_client.post(
        "/api/v1/auth/verify-email/resend",
        {"email": "sixth@example.com"},
        format="json",
    )
    assert r6.status_code == 429


@pytest.mark.django_db
def test_password_reset_flow_revokes_sessions_unlocks_and_blocks_reuse(
    api_client: APIClient,
    django_capture_on_commit_callbacks: Any,
) -> None:
    user = User.objects.create_user(
        email="reset@example.com",
        password=VALID_PW,
        nickname="resetuser",
    )
    social_only = User(email="socialonly@example.com", nickname="socialonly")
    social_only.set_unusable_password()
    social_only.save()
    SocialAccount.objects.create(
        provider="google",
        uid="sub-social-only",
        user=social_only,
        email="socialonly@example.com",
    )

    # Create active refresh session before reset.
    login_res = api_client.post(
        "/api/v1/auth/login",
        {"email": "reset@example.com", "password": VALID_PW},
        format="json",
    )
    saved_refresh = login_res.cookies[REFRESH_COOKIE].value

    # Lock the account with 5 wrong logins.
    for idx in range(5):
        api_client.post(
            "/api/v1/auth/login",
            {"email": "reset@example.com", "password": f"BadPass{idx}"},
            format="json",
        )
    locked = api_client.post(
        "/api/v1/auth/login",
        {"email": "reset@example.com", "password": VALID_PW},
        format="json",
    )
    assert locked.status_code == 423

    # Request reset for existing local, nonexistent, and social-only: all 202, only local mails.
    with django_capture_on_commit_callbacks(execute=True):
        r_local = api_client.post(
            "/api/v1/auth/password/reset",
            {"email": "reset@example.com"},
            format="json",
        )
        r_missing = api_client.post(
            "/api/v1/auth/password/reset",
            {"email": "noone@example.com"},
            format="json",
        )
        r_social = api_client.post(
            "/api/v1/auth/password/reset",
            {"email": "socialonly@example.com"},
            format="json",
        )

    assert r_local.status_code == 202
    assert r_missing.status_code == 202
    assert r_social.status_code == 202
    assert len(mail.outbox) == 1
    assert "/auth/password?token=" in mail.outbox[0].body
    token = extract_query_token(mail.outbox[0].body)

    # Weak password fails validation (400) without consuming the token.
    weak = api_client.post(
        "/api/v1/auth/password/reset/confirm",
        {"token": token, "new_password": "weak"},
        format="json",
    )
    assert weak.status_code == 400

    # Valid confirm returns 200, revokes all refresh sessions, and unlocks login.
    confirm = api_client.post(
        "/api/v1/auth/password/reset/confirm",
        {"token": token, "new_password": NEW_PW},
        format="json",
    )
    assert confirm.status_code == 200
    assert confirm.json()["data"] == {"reset": True}

    # Reusing the same reset token fails.
    reuse = api_client.post(
        "/api/v1/auth/password/reset/confirm",
        {"token": token, "new_password": "AnotherPass789"},
        format="json",
    )
    assert reuse.status_code == 400

    # Previous refresh cookie is revoked.
    api_client.cookies[REFRESH_COOKIE] = saved_refresh
    ref_after = api_client.post(
        "/api/v1/auth/token/refresh",
        HTTP_ORIGIN=settings.DOMAIN,
    )
    assert ref_after.status_code == 401

    # Lockout is cleared and new password logs in cleanly.
    user.refresh_from_db()
    assert user.email_verified_at is not None
    new_login = api_client.post(
        "/api/v1/auth/login",
        {"email": "reset@example.com", "password": NEW_PW},
        format="json",
    )
    assert new_login.status_code == 200


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
def test_send_email_task_retries_transient_smtp_error_and_records_redacted_dlq(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _always_fail(**_kwargs: Any) -> None:
        raise smtplib.SMTPConnectError(421, b"Service temporarily unavailable")

    monkeypatch.setattr("apps.accounts.tasks.deliver_email", _always_fail)
    payload = {
        "to": "secret.person@example.com",
        "subject": "인증 안내",
        "text": "body",
        "html": "<p>body</p>",
        "kind": "verify",
    }

    # Retries 0, 1, 2 schedule exponential backoff retries (2s, 4s, 8s).
    for retry_num, expected_countdown in ((0, 2), (1, 4), (2, 8)):
        with pytest.raises(Retry) as exc_info:
            send_email_task.apply(kwargs=payload, retries=retry_num, throw=True)
        assert exc_info.value.when == expected_countdown

    # After 3rd retry (retries=3 == max_retries), record into DLQ with redacted email.
    send_email_task.apply(kwargs=payload, retries=3, throw=True)

    dlq_entries = get_redis().lrange(rkey("dlq", "accounts.send_email"), 0, -1)
    assert len(dlq_entries) == 1
    entry = json.loads(dlq_entries[0])
    assert "secret.person@example.com" not in json.dumps(entry)
    assert entry["payload"]["to"] == "***@***"

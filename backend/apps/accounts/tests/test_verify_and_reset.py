from __future__ import annotations

import json
import smtplib
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from celery.exceptions import Retry
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.db import InterfaceError, OperationalError
from django.test import override_settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient

from apps.accounts.models import SocialAccount, User
from apps.accounts.tasks import dispatch_auth_email_task, send_email_task
from apps.accounts.tests.conftest import extract_query_token
from apps.accounts.tokens import (
    email_verification_token_generator,
    make_password_reset_token,
    make_verify_email_token,
)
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


@pytest.mark.parametrize(
    "exc_factory",
    [
        lambda: smtplib.SMTPRecipientsRefused({"a@example.com": (550, b"No such user")}),
        lambda: smtplib.SMTPAuthenticationError(535, b"Auth failed"),
        lambda: smtplib.SMTPSenderRefused(550, b"Rejected", "noreply@localhost"),
    ],
)
@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
def test_permanent_smtp_errors_go_directly_to_dlq_without_retrying_l6(
    monkeypatch: pytest.MonkeyPatch,
    exc_factory: Any,
) -> None:
    calls = 0

    def _permanent_fail(**_kwargs: Any) -> None:
        nonlocal calls
        calls += 1
        raise exc_factory()

    monkeypatch.setattr("apps.accounts.tasks.deliver_email", _permanent_fail)

    send_email_task.apply(
        kwargs={
            "to": "bad@example.com",
            "subject": "인증",
            "text": "body",
            "html": "<p>body</p>",
            "kind": "verify",
        },
        retries=0,
        throw=True,
    )

    assert calls == 1
    dlq_entries = get_redis().lrange(rkey("dlq", "accounts.send_email"), 0, -1)
    assert len(dlq_entries) == 1
    assert "bad@example.com" not in dlq_entries[0]


@pytest.mark.django_db
def test_resend_and_reset_always_enqueue_single_unified_task_l11(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    published: list[tuple[Any, dict[str, Any]]] = []

    def _capture(task: Any, *args: Any, **kwargs: Any) -> None:
        published.append((task, kwargs))

    monkeypatch.setattr("apps.accounts.services.publish_on_commit", _capture)
    User.objects.create_user(email="real@example.com", password=VALID_PW, nickname="realusr")

    api_client.post(
        "/api/v1/auth/verify-email/resend", {"email": "real@example.com"}, format="json"
    )
    api_client.post(
        "/api/v1/auth/verify-email/resend", {"email": "ghost@example.com"}, format="json"
    )
    api_client.post("/api/v1/auth/password/reset", {"email": "real@example.com"}, format="json")
    api_client.post("/api/v1/auth/password/reset", {"email": "ghost@example.com"}, format="json")

    assert len(published) == 4
    assert all(task is dispatch_auth_email_task for task, _ in published)
    assert [kw["kind"] for _, kw in published] == [
        "verify_resend",
        "verify_resend",
        "password_reset",
        "password_reset",
    ]


@pytest.mark.django_db
def test_token_expiry_uid_tampering_and_cross_purpose_rejection(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_a = User.objects.create_user(email="a@example.com", password=VALID_PW, nickname="useraaa")
    user_b = User.objects.create_user(email="b@example.com", password=VALID_PW, nickname="userbbb")

    verify_token = make_verify_email_token(user_a)
    reset_token = make_password_reset_token(user_a)

    # Cross-purpose use is rejected: reset token in verify, verify token in reset confirm.
    assert (
        api_client.post(
            "/api/v1/auth/verify-email", {"token": reset_token}, format="json"
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            "/api/v1/auth/password/reset/confirm",
            {"token": verify_token, "new_password": NEW_PW},
            format="json",
        ).status_code
        == 400
    )

    # UID tampering on both verify and reset tokens is rejected.
    b_uidb64 = urlsafe_base64_encode(force_bytes(user_b.pk))
    tampered_verify = f"{b_uidb64}.{verify_token.split('.', 1)[1]}"
    tampered_reset = f"{b_uidb64}.{reset_token.split('.', 1)[1]}"
    assert (
        api_client.post(
            "/api/v1/auth/verify-email", {"token": tampered_verify}, format="json"
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            "/api/v1/auth/password/reset/confirm",
            {"token": tampered_reset, "new_password": NEW_PW},
            format="json",
        ).status_code
        == 400
    )

    # Password reset token expires after PASSWORD_RESET_TIMEOUT (1h + 5s).
    future = datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=3605)
    monkeypatch.setattr(default_token_generator, "_now", lambda: future)
    expired_reset = api_client.post(
        "/api/v1/auth/password/reset/confirm",
        {"token": reset_token, "new_password": NEW_PW},
        format="json",
    )
    assert expired_reset.status_code == 400
    assert expired_reset.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.parametrize("db_exc_cls", [OperationalError, InterfaceError])
@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
def test_dispatch_auth_email_retries_transient_db_errors_and_records_redacted_dlq_n2(
    monkeypatch: pytest.MonkeyPatch,
    db_exc_cls: type[Exception],
) -> None:
    def _db_down(*_args: Any, **_kwargs: Any) -> Any:
        raise db_exc_cls("connection closed")

    monkeypatch.setattr("apps.accounts.services.prepare_auth_email", _db_down)
    payload = {"kind": "password_reset", "email": "db.outage@example.com"}

    for retry_num, expected_countdown in ((0, 2), (1, 4), (2, 8)):
        with pytest.raises(Retry) as exc_info:
            dispatch_auth_email_task.apply(kwargs=payload, retries=retry_num, throw=True)
        assert exc_info.value.when == expected_countdown

    # Exhausting retries records redacted DLQ entry instead of dropping silently.
    dispatch_auth_email_task.apply(kwargs=payload, retries=3, throw=True)
    entries = get_redis().lrange(rkey("dlq", "accounts.dispatch_auth_email"), 0, -1)
    assert len(entries) == 1
    entry = json.loads(entries[0])
    assert "db.outage@example.com" not in json.dumps(entry)
    assert entry["payload"]["email"] == "***@***"

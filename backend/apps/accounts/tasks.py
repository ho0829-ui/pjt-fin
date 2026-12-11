from __future__ import annotations

import logging
import smtplib
from typing import Any

from celery import shared_task
from django.db import InterfaceError, OperationalError

from apps.accounts.mail import deliver_email
from apps.common.tasks import record_dlq

logger = logging.getLogger(__name__)

# Permanent SMTP failures must go directly to DLQ without retrying (L6).
_PERMANENT_MAIL_ERRORS = (
    smtplib.SMTPRecipientsRefused,
    smtplib.SMTPAuthenticationError,
    smtplib.SMTPSenderRefused,
)
_TRANSIENT_MAIL_ERRORS = (OSError, smtplib.SMTPException)
_TRANSIENT_DB_ERRORS = (OperationalError, InterfaceError)


def _deliver_with_retry_or_dlq(
    task: Any,
    *,
    task_name: str,
    to: str,
    subject: str,
    text: str,
    html: str,
    kind: str,
) -> None:
    try:
        deliver_email(to=to, subject=subject, text=text, html=html)
    except _PERMANENT_MAIL_ERRORS as exc:
        logger.error("Permanent SMTP error kind=%s error=%s", kind, type(exc).__name__)
        record_dlq(
            task_name,
            {"kind": kind, "to": to, "subject": subject},
            exc,
        )
    except _TRANSIENT_MAIL_ERRORS as exc:
        retries = int(getattr(task.request, "retries", 0))
        if retries < task.max_retries:
            countdown = 2 ** (retries + 1)
            logger.warning(
                "Transient mail error kind=%s retry=%s/%s error=%s",
                kind,
                retries + 1,
                task.max_retries,
                type(exc).__name__,
            )
            raise task.retry(exc=exc, countdown=countdown) from exc
        logger.error("Mail delivery exhausted retries kind=%s error=%s", kind, type(exc).__name__)
        record_dlq(
            task_name,
            {"kind": kind, "to": to, "subject": subject},
            exc,
        )
    except Exception as exc:
        logger.error("Permanent mail delivery error kind=%s error=%s", kind, type(exc).__name__)
        record_dlq(
            task_name,
            {"kind": kind, "to": to, "subject": subject},
            exc,
        )


@shared_task(
    bind=True,
    name="accounts.send_email",
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def send_email_task(
    self: Any,
    *,
    to: str,
    subject: str,
    text: str,
    html: str,
    kind: str = "generic",
) -> None:
    """Thin Celery wrapper around deliver_email with transient retry and DLQ fallback (D56, L6)."""
    _deliver_with_retry_or_dlq(
        self,
        task_name="accounts.send_email",
        to=to,
        subject=subject,
        text=text,
        html=html,
        kind=kind,
    )


@shared_task(
    bind=True,
    name="accounts.dispatch_auth_email",
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def dispatch_auth_email_task(
    self: Any,
    *,
    kind: str,
    email: str,
) -> None:
    """Unified async task for resend/password-reset to eliminate response timing leaks (L11, N2)."""
    from apps.accounts.services import prepare_auth_email

    try:
        mail = prepare_auth_email(kind=kind, email=email)
    except _TRANSIENT_DB_ERRORS as exc:
        retries = int(getattr(self.request, "retries", 0))
        if retries < self.max_retries:
            countdown = 2 ** (retries + 1)
            logger.warning(
                "Transient DB error in dispatch_auth_email kind=%s retry=%s/%s error=%s",
                kind,
                retries + 1,
                self.max_retries,
                type(exc).__name__,
            )
            raise self.retry(exc=exc, countdown=countdown) from exc
        logger.error(
            "DB error exhausted retries in dispatch_auth_email kind=%s error=%s",
            kind,
            type(exc).__name__,
        )
        record_dlq(
            "accounts.dispatch_auth_email",
            {"kind": kind, "email": email},
            exc,
        )
        return

    if mail is None:
        return
    _deliver_with_retry_or_dlq(
        self,
        task_name="accounts.dispatch_auth_email",
        to=mail.to,
        subject=mail.subject,
        text=mail.text,
        html=mail.html,
        kind=kind,
    )

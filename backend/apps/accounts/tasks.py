from __future__ import annotations

import logging
import smtplib
from typing import Any

from celery import shared_task

from apps.accounts.mail import deliver_email
from apps.common.tasks import record_dlq

logger = logging.getLogger(__name__)

_TRANSIENT_MAIL_ERRORS = (OSError, smtplib.SMTPException)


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
    """Thin Celery wrapper around deliver_email with transient retry and DLQ fallback (D56)."""
    try:
        deliver_email(to=to, subject=subject, text=text, html=html)
    except _TRANSIENT_MAIL_ERRORS as exc:
        retries = int(getattr(self.request, "retries", 0))
        if retries < self.max_retries:
            countdown = 2 ** (retries + 1)
            logger.warning(
                "Transient mail error kind=%s retry=%s/%s error=%s",
                kind,
                retries + 1,
                self.max_retries,
                type(exc).__name__,
            )
            raise self.retry(exc=exc, countdown=countdown) from exc
        logger.error("Mail delivery exhausted retries kind=%s error=%s", kind, type(exc).__name__)
        record_dlq(
            "accounts.send_email",
            {"kind": kind, "to": to, "subject": subject},
            exc,
        )
    except Exception as exc:
        logger.error("Permanent mail delivery error kind=%s error=%s", kind, type(exc).__name__)
        record_dlq(
            "accounts.send_email",
            {"kind": kind, "to": to, "subject": subject},
            exc,
        )

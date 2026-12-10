"""Outgoing mail for Core (verification / password reset).

``MAIL_BACKEND=smtp`` -> :class:`SmtpMailSender` (local Mailpit), ``ses`` -> :class:`SesMailSender`
(placeholder until F-INFRA). Routes depend on :func:`get_mail_sender`, which tests override.
"""

from dataclasses import dataclass
from typing import Protocol

from campus_common import get_settings


@dataclass(frozen=True)
class MailMessage:
    to: str
    subject: str
    text: str
    html: str


class MailSender(Protocol):
    async def send(self, message: MailMessage) -> None: ...


def get_mail_sender() -> MailSender:
    settings = get_settings()
    if settings.mail_backend == "ses":
        from app.mail.ses import SesMailSender

        return SesMailSender(region=settings.aws_region, sender=settings.mail_from)

    from app.mail.smtp import SmtpMailSender

    return SmtpMailSender(
        host=settings.smtp_host,
        port=settings.smtp_port,
        sender=settings.mail_from,
    )


__all__ = ["MailMessage", "MailSender", "get_mail_sender"]

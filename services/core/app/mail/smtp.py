"""SMTP sender (local Mailpit). stdlib smtplib run in the thread pool, no extra dependency."""

import smtplib
from email.message import EmailMessage

from starlette.concurrency import run_in_threadpool

from app.mail import MailMessage

SMTP_TIMEOUT_SEC = 10


class SmtpMailSender:
    def __init__(self, *, host: str, port: int, sender: str) -> None:
        self._host = host
        self._port = port
        self._sender = sender

    def _build(self, message: MailMessage) -> EmailMessage:
        mime = EmailMessage()
        mime["From"] = self._sender
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime.set_content(message.text)
        mime.add_alternative(message.html, subtype="html")
        return mime

    def _send_sync(self, message: MailMessage) -> None:
        with smtplib.SMTP(self._host, self._port, timeout=SMTP_TIMEOUT_SEC) as client:
            client.send_message(self._build(message))

    async def send(self, message: MailMessage) -> None:
        await run_in_threadpool(self._send_sync, message)

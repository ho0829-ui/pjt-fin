"""AWS SES sender — placeholder. Implemented with F-INFRA (SES domain + IAM role)."""

from app.mail import MailMessage


class SesMailSender:
    def __init__(self, *, region: str, sender: str) -> None:
        self._region = region
        self._sender = sender

    async def send(self, message: MailMessage) -> None:
        raise NotImplementedError("MAIL_BACKEND=ses is not implemented yet (F-INFRA)")

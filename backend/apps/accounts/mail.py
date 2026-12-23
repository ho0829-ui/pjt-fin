from __future__ import annotations

from dataclasses import dataclass
from html import escape
from urllib.parse import urlencode

from django.conf import settings
from django.core.mail import EmailMultiAlternatives

from apps.accounts.web import site_url

# 화면의 이름(frontend/src/brand.ts)과 같아야 한다.
SERVICE_NAME = "컴원정"
VERIFY_EMAIL_PATH = "/auth/verify-email"
RESET_PASSWORD_PATH = "/auth/password"


@dataclass(frozen=True)
class MailMessage:
    to: str
    subject: str
    text: str
    html: str


def verify_email_link(token: str) -> str:
    return site_url(f"{VERIFY_EMAIL_PATH}?{urlencode({'token': token})}")


def password_reset_link(token: str) -> str:
    return site_url(f"{RESET_PASSWORD_PATH}?{urlencode({'token': token})}")


def _render_html(title: str, body: str, link: str, button: str, footer: str) -> str:
    return (
        '<!doctype html><html><body style="font-family:sans-serif">'
        f"<h2>{escape(title)}</h2><p>{escape(body)}</p>"
        f'<p><a href="{escape(link, quote=True)}">{escape(button)}</a></p>'
        f'<p style="color:#666;font-size:12px">{escape(footer)}</p>'
        "</body></html>"
    )


def build_verification_mail(to: str, nickname: str, token: str) -> MailMessage:
    hours = int(getattr(settings, "EMAIL_VERIFY_TTL_HOURS", 24))
    link = verify_email_link(token)
    title = "이메일 인증"
    body = f"{nickname} 연구원님, 아래 버튼을 눌러 이메일을 인증해 주세요."
    footer = (
        f"링크는 {hours}시간 동안 한 번만 쓸 수 있어요. "
        "직접 가입하지 않았다면 이 메일을 무시하세요."
    )
    return MailMessage(
        to=to,
        subject=f"[{SERVICE_NAME}] {title}",
        text=f"{body}\n\n{link}\n\n{footer}\n",
        html=_render_html(title, body, link, "이메일 인증하기", footer),
    )


def build_password_reset_mail(to: str, nickname: str, token: str) -> MailMessage:
    minutes = max(1, int(getattr(settings, "PASSWORD_RESET_TIMEOUT", 3600)) // 60)
    link = password_reset_link(token)
    title = "비밀번호 재설정"
    body = f"{nickname} 연구원님, 아래 버튼을 눌러 새 비밀번호를 정해 주세요."
    footer = (
        f"링크는 {minutes}분 동안 한 번만 쓸 수 있어요. 요청하지 않았다면 이 메일을 무시하세요."
    )
    return MailMessage(
        to=to,
        subject=f"[{SERVICE_NAME}] {title}",
        text=f"{body}\n\n{link}\n\n{footer}\n",
        html=_render_html(title, body, link, "비밀번호 재설정하기", footer),
    )


def deliver_email(*, to: str, subject: str, text: str, html: str) -> None:
    """Pure service function sending an HTML+text email via Django's configured backend."""
    email = EmailMultiAlternatives(
        subject=subject,
        body=text,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[to],
    )
    email.attach_alternative(html, "text/html")
    email.send(fail_silently=False)

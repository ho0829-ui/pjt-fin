"""Mail bodies. One-time tokens go in the URL fragment (#token=) so they never reach
server, CDN or proxy access logs; S04/S05 read them from ``location.hash``."""

from html import escape

from app.mail import MailMessage

VERIFY_EMAIL_PATH = "/auth/verify-email"
RESET_PASSWORD_PATH = "/auth/password"


def _html(title: str, body: str, link: str, button: str, footer: str) -> str:
    return (
        '<!doctype html><html><body style="font-family:sans-serif">'
        f"<h2>{escape(title)}</h2><p>{escape(body)}</p>"
        f'<p><a href="{escape(link, quote=True)}">{escape(button)}</a></p>'
        f'<p style="color:#666;font-size:12px">{escape(footer)}</p>'
        "</body></html>"
    )


def verification_mail(to: str, nickname: str, link: str) -> MailMessage:
    title = "CS 캠퍼스 이메일 인증"
    body = f"{nickname} 연구원님, 아래 버튼을 눌러 이메일을 인증해 주세요."
    footer = "링크는 24시간 동안 한 번만 쓸 수 있어요. 직접 가입하지 않았다면 이 메일을 무시하세요."
    return MailMessage(
        to=to,
        subject=f"[CS 캠퍼스] {title}",
        text=f"{body}\n\n{link}\n\n{footer}\n",
        html=_html(title, body, link, "이메일 인증하기", footer),
    )


def password_reset_mail(to: str, nickname: str, link: str) -> MailMessage:
    title = "CS 캠퍼스 비밀번호 재설정"
    body = f"{nickname} 연구원님, 아래 버튼을 눌러 새 비밀번호를 정해 주세요."
    footer = "링크는 30분 동안 한 번만 쓸 수 있어요. 요청하지 않았다면 이 메일을 무시하세요."
    return MailMessage(
        to=to,
        subject=f"[CS 캠퍼스] {title}",
        text=f"{body}\n\n{link}\n\n{footer}\n",
        html=_html(title, body, link, "비밀번호 재설정하기", footer),
    )

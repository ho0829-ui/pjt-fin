"""Unit checks: input rules, token types, mail links, and the SMTP sender against a fake
SMTP server (CI has no Mailpit)."""

import asyncio
import email
from email import policy

import pytest
from tests.auth.conftest import TEST_JWT_SECRET

from app.mail import MailMessage, get_mail_sender
from app.mail.ses import SesMailSender
from app.mail.smtp import SmtpMailSender
from app.mail.templates import password_reset_mail, verification_mail
from app.security.google_oauth import nickname_from_profile
from app.security.nickname import check_nickname
from app.security.passwords import check_password_strength, hash_password, verify_password
from app.security.tokens import decode_refresh_token, issue_access_token, issue_refresh_token
from campus_common import decode_access_token, get_settings


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(" 연구원_1 ", "연구원_1"), ("ＡＢＣ12", "ABC12"), ("cs_lover", "cs_lover")],
)
def test_nickname_normalized(raw: str, expected: str) -> None:
    assert check_nickname(raw) == expected


@pytest.mark.parametrize(
    "bad", ["a", "x" * 13, "관리자", "ADMIN", "admin_01", "지도교수", "fuck_you", "ㅋㅋ", "a b"]
)
def test_nickname_rejected(bad: str) -> None:
    with pytest.raises(ValueError):
        check_nickname(bad)


def test_nickname_from_google_profile() -> None:
    assert nickname_from_profile("Kim Coder") == "KimCoder"
    assert nickname_from_profile("관리자").startswith("연구원")
    assert nickname_from_profile(None).startswith("연구원")


@pytest.mark.parametrize("bad", ["short1", "lettersonly", "12345678", "a1" * 65])
def test_password_strength_rejected(bad: str) -> None:
    with pytest.raises(ValueError):
        check_password_strength(bad)


async def test_argon2id_hash_and_dummy_verify() -> None:
    hashed = await hash_password("campus2026!")
    assert hashed.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert await verify_password(hashed, "campus2026!") is True
    assert await verify_password(hashed, "wrong") is False
    # No account: still runs a verify, and never succeeds.
    assert await verify_password(None, "campus2026!") is False
    assert await verify_password("!not-a-hash", "anything") is False


def test_access_and_refresh_tokens_are_not_interchangeable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    get_settings.cache_clear()
    try:
        access, expires_in = issue_access_token(42)
        assert expires_in == get_settings().jwt_access_ttl_min * 60
        assert decode_access_token(access) == 42
        assert decode_refresh_token(access) is None

        refresh = issue_refresh_token(42, "sid-1", "jti-1")
        claims = decode_refresh_token(refresh)
        assert claims is not None and (claims.user_id, claims.sid, claims.jti) == (
            42,
            "sid-1",
            "jti-1",
        )
        with pytest.raises(Exception) as excinfo:
            decode_access_token(refresh)
        assert getattr(excinfo.value, "status", None) == 401
        assert decode_refresh_token("garbage") is None
        assert decode_refresh_token(None) is None
    finally:
        get_settings.cache_clear()


def test_mail_templates_put_token_in_fragment_and_escape_html() -> None:
    link = "http://web.test/auth/verify-email#token=abc"
    mail = verification_mail("a@example.com", "<b>닉</b>", link)
    assert link in mail.text
    assert "<b>닉</b>" not in mail.html and "&lt;b&gt;" in mail.html
    reset = password_reset_mail("a@example.com", "닉", "http://web.test/auth/password#token=x")
    assert "30분" in reset.text


def test_mail_backend_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAIL_BACKEND", "ses")
    get_settings.cache_clear()
    try:
        assert isinstance(get_mail_sender(), SesMailSender)
        monkeypatch.setenv("MAIL_BACKEND", "smtp")
        get_settings.cache_clear()
        assert isinstance(get_mail_sender(), SmtpMailSender)
    finally:
        get_settings.cache_clear()


async def test_ses_sender_is_a_placeholder() -> None:
    sender = SesMailSender(region="ap-northeast-2", sender="noreply@example.com")
    with pytest.raises(NotImplementedError):
        await sender.send(MailMessage(to="a@example.com", subject="s", text="t", html="<p>t</p>"))


async def test_smtp_sender_delivers_to_fake_smtp_server() -> None:
    received: list[bytes] = []

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.write(b"220 fake-smtp ready\r\n")
        await writer.drain()
        while line := await reader.readline():
            command = line.decode().strip().upper()
            if command.startswith(("EHLO", "HELO")):
                writer.write(b"250 fake-smtp\r\n")
            elif command.startswith(("MAIL FROM", "RCPT TO", "RSET", "NOOP")):
                writer.write(b"250 OK\r\n")
            elif command == "DATA":
                writer.write(b"354 end with .\r\n")
                await writer.drain()
                body = bytearray()
                while (chunk := await reader.readline()) != b".\r\n":
                    body.extend(chunk)
                received.append(bytes(body))
                writer.write(b"250 queued\r\n")
            elif command == "QUIT":
                writer.write(b"221 bye\r\n")
                await writer.drain()
                break
            else:
                writer.write(b"502 not implemented\r\n")
            await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        sender = SmtpMailSender(host="127.0.0.1", port=port, sender="noreply@campus.test")
        await sender.send(
            verification_mail(
                "new@example.com", "연구원", "http://web.test/auth/verify-email#token=t1"
            )
        )
    finally:
        server.close()
        await server.wait_closed()

    assert len(received) == 1
    parsed = email.message_from_bytes(received[0], policy=policy.default)
    assert parsed["To"] == "new@example.com"
    assert parsed["From"] == "noreply@campus.test"
    assert "이메일 인증" in str(parsed["Subject"])
    text_part = parsed.get_body(preferencelist=("plain",))
    assert text_part is not None
    assert "#token=t1" in text_part.get_content()

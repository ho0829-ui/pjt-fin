"""Google OAuth 2.0 (Authorization Code + PKCE S256) through Authlib's httpx client.

Authlib builds the authorization URL (state, code_challenge) and performs the token
exchange (code + code_verifier). We keep state/verifier in Redis + a state cookie ourselves,
so Starlette's SessionMiddleware (and a main.py change) is not needed.

Authlib's httpx integration runs on ``httpx2`` (declared as a core dependency so the image
matches the dev venv). Tests override :func:`get_google_client_factory` with a client on an
``httpx2.MockTransport`` fake Google server, so no test talks to Google.
"""

import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass

import httpx2
from authlib.common.security import generate_token
from authlib.integrations.base_client import OAuthError
from authlib.integrations.httpx_client import AsyncOAuth2Client

from app.security.nickname import NICKNAME_MAX_LEN, check_nickname, normalize_nickname
from campus_common import get_settings

GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GOOGLE_SCOPE = "openid email profile"
GOOGLE_HTTP_TIMEOUT_SEC = 10.0
CODE_VERIFIER_LEN = 64

GoogleClientFactory = Callable[[], AsyncOAuth2Client]


class GoogleLoginError(Exception):
    """Any Google login failure; ``reason`` is a short, secret-free label for logs."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class GoogleProfile:
    sub: str
    email: str | None
    email_verified: bool
    name: str | None


def google_configured() -> bool:
    settings = get_settings()
    secret = settings.google_client_secret
    return bool(settings.google_client_id and secret is not None and secret.get_secret_value())


def make_google_client_factory(
    transport: httpx2.AsyncBaseTransport | None = None,
) -> GoogleClientFactory:
    """Factory of OAuth clients built from settings (``transport`` lets tests fake Google)."""

    def factory() -> AsyncOAuth2Client:
        settings = get_settings()
        secret = settings.google_client_secret
        extra = {"transport": transport} if transport is not None else {}
        return AsyncOAuth2Client(
            client_id=settings.google_client_id,
            client_secret=secret.get_secret_value() if secret is not None else None,
            redirect_uri=settings.google_redirect_uri,
            scope=GOOGLE_SCOPE,
            code_challenge_method="S256",
            timeout=GOOGLE_HTTP_TIMEOUT_SEC,
            **extra,
        )

    return factory


def get_google_client_factory() -> GoogleClientFactory:
    """FastAPI dependency (overridden in tests)."""
    return make_google_client_factory()


async def build_authorization(factory: GoogleClientFactory) -> tuple[str, str, str]:
    """Return ``(authorization_url, state, code_verifier)``."""
    verifier = generate_token(CODE_VERIFIER_LEN)
    async with factory() as client:
        url, state = client.create_authorization_url(
            GOOGLE_AUTHORIZE_URL,
            code_verifier=verifier,
            prompt="select_account",
        )
    return url, state, verifier


async def exchange_code(factory: GoogleClientFactory, code: str, verifier: str) -> GoogleProfile:
    """Exchange the code (with the PKCE verifier) and read the OpenID userinfo."""
    try:
        async with factory() as client:
            await client.fetch_token(GOOGLE_TOKEN_URL, code=code, code_verifier=verifier)
            response = await client.get(GOOGLE_USERINFO_URL)
            response.raise_for_status()
            data = response.json()
    except OAuthError as exc:
        raise GoogleLoginError("token_exchange_failed") from exc
    except (httpx2.HTTPError, ValueError) as exc:
        raise GoogleLoginError("google_http_error") from exc

    sub = data.get("sub") if isinstance(data, dict) else None
    if not isinstance(sub, str) or not sub:
        raise GoogleLoginError("userinfo_missing_sub")
    email = data.get("email")
    name = data.get("name")
    return GoogleProfile(
        sub=sub,
        email=email.strip().lower() if isinstance(email, str) and email.strip() else None,
        email_verified=data.get("email_verified") is True,
        name=name if isinstance(name, str) else None,
    )


def nickname_from_profile(name: str | None) -> str:
    """Google display name -> a valid nickname, else ``연구원NNNN``."""
    if name:
        cleaned = re.sub(r"[^0-9A-Za-z_가-힣]", "", normalize_nickname(name))[:NICKNAME_MAX_LEN]
        try:
            return check_nickname(cleaned)
        except ValueError:
            pass
    return f"연구원{secrets.randbelow(9000) + 1000}"

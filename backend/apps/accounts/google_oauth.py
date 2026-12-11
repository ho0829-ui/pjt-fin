from __future__ import annotations

import base64
import hashlib
import re
import secrets
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
from django.conf import settings

from apps.accounts.models import NICKNAME_MAX_LENGTH
from apps.accounts.validators import validate_nickname
from apps.common.exceptions import ApiError, ErrorCode

GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GOOGLE_SCOPE = "openid email profile"
GOOGLE_HTTP_TIMEOUT_SEC = 10.0
GOOGLE_PROVIDER = "google"


@dataclass(frozen=True)
class GoogleProfile:
    sub: str
    email: str | None
    email_verified: bool
    name: str | None


def google_configured() -> bool:
    return bool(
        getattr(settings, "GOOGLE_CLIENT_ID", "") and getattr(settings, "GOOGLE_CLIENT_SECRET", "")
    )


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def build_authorization() -> tuple[str, str, str]:
    """Build Google OAuth2 Authorization Code + PKCE(S256) URL, state, and verifier."""
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": GOOGLE_SCOPE,
        "state": state,
        "code_challenge": _pkce_challenge(verifier),
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"{GOOGLE_AUTHORIZE_URL}?{urlencode(params)}", state, verifier


def make_http_client() -> httpx.Client:
    """Create the httpx client used for Google token/userinfo calls (monkeypatched in tests)."""
    return httpx.Client(timeout=GOOGLE_HTTP_TIMEOUT_SEC)


def exchange_code(code: str, code_verifier: str) -> GoogleProfile:
    """Exchange authorization code + PKCE verifier for Google userinfo (secret-free errors)."""
    try:
        with make_http_client() as client:
            token_resp = client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                    "grant_type": "authorization_code",
                    "code_verifier": code_verifier,
                },
            )
            if 400 <= token_resp.status_code < 500:
                raise ApiError(
                    400,
                    ErrorCode.VALIDATION_FAILED,
                    "Google 인증 코드가 유효하지 않거나 만료되었어요.",
                    details={"code": ["유효하지 않은 인증 코드예요."]},
                )
            token_resp.raise_for_status()
            token_data = token_resp.json()
            access_token = token_data.get("access_token") if isinstance(token_data, dict) else None
            if not isinstance(access_token, str) or not access_token:
                raise ApiError(
                    503,
                    ErrorCode.SERVICE_UNAVAILABLE,
                    "Google 인증 응답을 처리할 수 없어요.",
                )

            userinfo_resp = client.get(
                GOOGLE_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            userinfo_resp.raise_for_status()
            data = userinfo_resp.json()
    except ApiError:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        raise ApiError(
            503,
            ErrorCode.SERVICE_UNAVAILABLE,
            "Google 로그인 서버와 통신할 수 없어요. 잠시 후 다시 시도해 주세요.",
        ) from exc

    sub = data.get("sub") if isinstance(data, dict) else None
    if not isinstance(sub, str) or not sub:
        raise ApiError(
            503,
            ErrorCode.SERVICE_UNAVAILABLE,
            "Google 계정 정보를 확인할 수 없어요.",
        )

    raw_email = data.get("email")
    email = raw_email.strip().lower() if isinstance(raw_email, str) and raw_email.strip() else None
    raw_name = data.get("name")
    name = raw_name if isinstance(raw_name, str) else None
    return GoogleProfile(
        sub=sub,
        email=email,
        email_verified=data.get("email_verified") is True,
        name=name,
    )


def base_nickname_from_profile(name: str | None) -> str:
    """Convert Google display name to a valid base nickname, else '연구원NNNN'."""
    if name:
        cleaned = re.sub(r"[^0-9A-Za-z_가-힣]", "", name)[:NICKNAME_MAX_LENGTH]
        try:
            return validate_nickname(cleaned)
        except ValueError:
            pass
    return f"연구원{secrets.randbelow(9000) + 1000}"


def numbered_nickname(base: str, suffix_num: int) -> str:
    """Append a numeric suffix while staying within NICKNAME_MAX_LENGTH."""
    suffix = str(suffix_num)
    prefix_len = max(1, NICKNAME_MAX_LENGTH - len(suffix))
    candidate = f"{base[:prefix_len]}{suffix}"
    try:
        return validate_nickname(candidate)
    except ValueError:
        return f"연구원{secrets.randbelow(9000) + 1000}"

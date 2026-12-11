from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.contrib.auth import get_user_model
from rest_framework.authentication import BaseAuthentication
from rest_framework.request import Request
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import ExpiredTokenError, TokenError
from rest_framework_simplejwt.tokens import AccessToken

from apps.common.exceptions import AuthRequired, ErrorCode, Forbidden
from apps.common.redis import get_redis, rkey


@dataclass(frozen=True)
class GuestPrincipal:
    """Principal attached to request.user when authenticated via GuestTokenAuthentication.

    Exposes is_authenticated=True, is_anonymous=False, and pk=guest_id so DRF throttles
    and helpers that inspect request.user work without AttributeError (L8).
    """

    guest_id: str
    nickname: str
    token: str
    is_authenticated: bool = True
    is_anonymous: bool = False
    is_guest: bool = True

    @property
    def pk(self) -> str:
        return self.guest_id


def _extract_bearer_token(request: Request) -> str | None:
    auth_header = request.META.get("HTTP_AUTHORIZATION")
    if not isinstance(auth_header, str) or not auth_header:
        return None
    parts = auth_header.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1]


class BearerAuthentication(JWTAuthentication):
    """Access-JWT Bearer authentication backed by djangorestframework-simplejwt.

    - No Authorization header (or non-Bearer header) -> None (anonymous; Session/Basic stay off).
    - Token without '.' (guest token candidate) -> 401 AUTH_REQUIRED on standard endpoints.
    - Expired JWT -> 401 AUTH_TOKEN_EXPIRED.
    - Invalid signature/malformed/inactive/deleted user -> 401 AUTH_REQUIRED.
    - Reads the user from DB on every request so role/email_verified_at take effect immediately.
    """

    def authenticate_header(self, request: Request) -> str:
        return "Bearer"

    def _handle_guest_candidate(self, raw_token: str) -> None:
        raise AuthRequired(code=ErrorCode.AUTH_REQUIRED, message="로그인이 필요해요.")

    def authenticate(self, request: Request) -> tuple[Any, Any] | None:
        if getattr(request, "_optional_guest_anonymous", False):
            return None
        raw_token = _extract_bearer_token(request)
        if raw_token is None:
            return None

        if "." not in raw_token:
            self._handle_guest_candidate(raw_token)

        try:
            validated_token = AccessToken(raw_token)  # type: ignore[arg-type]
        except ExpiredTokenError as exc:
            raise AuthRequired(
                code=ErrorCode.AUTH_TOKEN_EXPIRED,
                message="로그인이 만료되었어요.",
            ) from exc
        except TokenError as exc:
            raise AuthRequired(
                code=ErrorCode.AUTH_REQUIRED,
                message="로그인이 필요해요.",
            ) from exc

        user = self._load_active_user(validated_token)
        return user, validated_token

    def _load_active_user(self, validated_token: AccessToken) -> Any:
        user_model = get_user_model()
        raw_sub = validated_token.get("sub")
        try:
            user_id = int(str(raw_sub))
        except (TypeError, ValueError) as exc:
            raise AuthRequired(
                code=ErrorCode.AUTH_REQUIRED,
                message="로그인이 필요해요.",
            ) from exc

        try:
            user = user_model.objects.get(pk=user_id, is_active=True, deleted_at__isnull=True)
        except user_model.DoesNotExist as exc:
            raise AuthRequired(
                code=ErrorCode.AUTH_REQUIRED,
                message="로그인이 필요해요.",
            ) from exc
        return user


class AssistantBearerAuthentication(BearerAuthentication):
    """Bearer auth for AI assistant endpoints: guest tokens receive 403 GUEST_NOT_ALLOWED (D43)."""

    def _handle_guest_candidate(self, raw_token: str) -> None:
        raise Forbidden(
            code=ErrorCode.GUEST_NOT_ALLOWED,
            message="게스트는 AI 기능을 사용할 수 없어요.",
        )


class GuestTokenAuthentication(BaseAuthentication):
    """Guest token authentication (Redis guest:{token}) for Golden Bell endpoints only.

    Authentication class ordering rule (L8):
      Always list GuestTokenAuthentication BEFORE BearerAuthentication, e.g.
      `authentication_classes = [GuestTokenAuthentication, BearerAuthentication]`.
      BearerAuthentication rejects dot-free tokens with 401 before later authenticators run.

    Missing or expired guest tokens raise 401 AUTH_REQUIRED. For optional-auth Golden Bell
    endpoints (such as results, 04-api.md §0), use OptionalGuestTokenAuthentication instead.
    """

    allow_expired_as_anonymous: bool = False

    def authenticate_header(self, request: Request) -> str:
        return "Bearer"

    def authenticate(self, request: Request) -> tuple[GuestPrincipal, str] | None:
        raw_token = _extract_bearer_token(request)
        if raw_token is None or "." in raw_token:
            return None

        data = get_redis().hgetall(rkey("guest", raw_token))
        if not data or not data.get("guest_id") or not data.get("nickname"):
            if self.allow_expired_as_anonymous:
                return None
            raise AuthRequired(
                code=ErrorCode.AUTH_REQUIRED,
                message="로그인이 필요해요.",
            )
        return (
            GuestPrincipal(
                guest_id=data["guest_id"],
                nickname=data["nickname"],
                token=raw_token,
            ),
            raw_token,
        )


class OptionalGuestTokenAuthentication(GuestTokenAuthentication):
    """Optional guest token auth for Golden Bell results (04-api.md §0, L8).

    Always place BEFORE BearerAuthentication:
      `authentication_classes = [OptionalGuestTokenAuthentication, BearerAuthentication]`.
    When a dot-free guest token is missing or expired, returns None (anonymous, 200 me=null)
    without falling through to BearerAuthentication's 401 rejection, while dotted JWTs still
    delegate to BearerAuthentication (so expired/invalid JWTs return 401).
    """

    allow_expired_as_anonymous = True

    def authenticate(self, request: Request) -> tuple[GuestPrincipal, str] | None:
        raw_token = _extract_bearer_token(request)
        if raw_token is None or "." in raw_token:
            return None

        data = get_redis().hgetall(rkey("guest", raw_token))
        if not data or not data.get("guest_id") or not data.get("nickname"):
            # Mark request so a trailing BearerAuthentication skips rejecting this expired guest.
            request._optional_guest_anonymous = True  # type: ignore[attr-defined]
            return None
        return (
            GuestPrincipal(
                guest_id=data["guest_id"],
                nickname=data["nickname"],
                token=raw_token,
            ),
            raw_token,
        )

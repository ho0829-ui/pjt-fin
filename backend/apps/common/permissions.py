from __future__ import annotations

from typing import Any

from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from apps.accounts.models import UserRole
from apps.common.authentication import GuestPrincipal
from apps.common.exceptions import ErrorCode, Forbidden


class IsEmailVerified(BasePermission):
    """Require an authenticated user with a verified email (D32 -> 403 EMAIL_NOT_VERIFIED)."""

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        if not user or not getattr(user, "is_authenticated", False):
            return False
        if isinstance(user, GuestPrincipal):
            raise Forbidden(
                code=ErrorCode.GUEST_NOT_ALLOWED,
                message="게스트는 이 기능을 사용할 수 없어요.",
            )
        if getattr(user, "email_verified_at", None) is None:
            raise Forbidden(
                code=ErrorCode.EMAIL_NOT_VERIFIED,
                message="이메일 인증이 필요해요.",
            )
        return True


class IsAdminRole(BasePermission):
    """Require an authenticated user with role == 'admin' (never inspects is_staff directly)."""

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        if not user or not getattr(user, "is_authenticated", False):
            return False
        if getattr(user, "role", None) != UserRole.ADMIN:
            raise Forbidden(
                code=ErrorCode.FORBIDDEN,
                message="접근 권한이 없어요.",
            )
        return True


class IsAuthenticatedOrGuest(BasePermission):
    """Allow either an authenticated User or a Golden Bell GuestPrincipal."""

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        if isinstance(user, GuestPrincipal):
            return True
        return bool(user and getattr(user, "is_authenticated", False))

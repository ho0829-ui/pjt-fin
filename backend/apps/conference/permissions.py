from __future__ import annotations

from typing import Any

from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from apps.accounts.models import User, UserRole

_SAFE_READ_METHODS = ("GET", "HEAD", "OPTIONS")


def is_admin_user(user: Any) -> bool:
    """Role-only admin check (never inspects is_staff directly)."""
    return isinstance(user, User) and user.role == UserRole.ADMIN


def is_active_user(user: Any) -> bool:
    """Withdrawn users are identified by is_active=False or deleted_at IS NOT NULL."""
    return (
        isinstance(user, User)
        and bool(user.is_active)
        and getattr(user, "deleted_at", None) is None
    )


class PublicReadAuthenticatedWrite(BasePermission):
    """Allow anonymous GET/HEAD/OPTIONS; require an authenticated User for writes."""

    def has_permission(self, request: Request, view: Any) -> bool:
        if request.method in _SAFE_READ_METHODS:
            return True
        return bool(request.user and getattr(request.user, "is_authenticated", False))

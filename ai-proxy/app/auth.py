"""Internal X-Internal-Token verification (constant-time byte comparison, D30, D61)."""

from __future__ import annotations

import hmac

from fastapi import Header

from app.config import get_settings
from app.errors import ForbiddenError

INTERNAL_TOKEN_HEADER = "X-Internal-Token"


def verify_internal_token(provided: str | None, expected: str) -> bool:
    """Return True iff expected is non-empty and matches provided in constant time."""
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


async def require_internal_token(
    x_internal_token: str | None = Header(default=None, alias=INTERNAL_TOKEN_HEADER),
) -> None:
    cfg = get_settings()
    if not verify_internal_token(x_internal_token, cfg.internal_api_token):
        raise ForbiddenError()

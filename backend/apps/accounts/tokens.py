from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator, default_token_generator
from django.utils.crypto import constant_time_compare
from django.utils.encoding import force_bytes
from django.utils.http import base36_to_int, urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework_simplejwt.tokens import AccessToken


class EmailVerificationTokenGenerator(PasswordResetTokenGenerator):
    """One-time email verification token generator (invalidated once email_verified_at changes)."""

    key_salt = "apps.accounts.tokens.EmailVerificationTokenGenerator"

    def _make_hash_value(self, user: Any, timestamp: int) -> str:
        verified_ts = user.email_verified_at.isoformat() if user.email_verified_at else ""
        return f"{user.pk}:{user.email or ''}:{verified_ts}:{timestamp}"

    def check_token(self, user: Any, token: str | None) -> bool:
        if not (user and token):
            return False
        try:
            ts_b36, _ = token.split("-")
        except ValueError:
            return False

        try:
            ts = base36_to_int(ts_b36)
        except ValueError:
            return False

        for secret in [self.secret, *self.secret_fallbacks]:
            if constant_time_compare(
                self._make_token_with_timestamp(user, ts, secret),
                token,
            ):
                break
        else:
            return False

        timeout_sec = int(getattr(settings, "EMAIL_VERIFY_TTL_HOURS", 24)) * 3600
        if (self._num_seconds(self._now()) - ts) > timeout_sec:
            return False

        return True


email_verification_token_generator = EmailVerificationTokenGenerator()


def issue_access_token(user: Any, *, lifetime_sec: int | None = None) -> tuple[str, int]:
    """Mint a simplejwt HS256 access token and return (token_str, expires_in_sec)."""
    token = AccessToken.for_user(user)
    if lifetime_sec is not None:
        token.set_exp(lifetime=timedelta(seconds=lifetime_sec))
        expires_in = lifetime_sec
    else:
        expires_in = int(token.lifetime.total_seconds())
    return str(token), expires_in


def make_compound_token(user: Any, generator: PasswordResetTokenGenerator) -> str:
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    return f"{uidb64}.{generator.make_token(user)}"


def make_verify_email_token(user: Any) -> str:
    return make_compound_token(user, email_verification_token_generator)


def make_password_reset_token(user: Any) -> str:
    return make_compound_token(user, default_token_generator)


def parse_compound_token(raw: str | None) -> tuple[int, str] | None:
    """Decode '{uidb64}.{token}' into (user_id, token) or None."""
    if not isinstance(raw, str) or "." not in raw:
        return None
    parts = raw.split(".", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None
    uidb64, token = parts
    try:
        uid_str = urlsafe_base64_decode(uidb64).decode("ascii")
        user_id = int(uid_str)
    except (ValueError, UnicodeDecodeError, OverflowError):
        return None
    return user_id, token

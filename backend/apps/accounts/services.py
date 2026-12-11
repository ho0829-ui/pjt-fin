from __future__ import annotations

import hmac
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any
from uuid import uuid4

from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.tokens import default_token_generator
from django.db import IntegrityError, transaction
from django.db.models.functions import Lower

from apps.accounts import google_oauth, sessions
from apps.accounts.mail import MailMessage, build_password_reset_mail, build_verification_mail
from apps.accounts.models import SocialAccount, User
from apps.accounts.tasks import dispatch_auth_email_task, send_email_task
from apps.accounts.tokens import (
    email_verification_token_generator,
    issue_access_token,
    make_password_reset_token,
    make_verify_email_token,
    parse_compound_token,
)
from apps.accounts.validators import validate_nickname
from apps.accounts.web import OAUTH_STATE_TTL_SEC
from apps.common.exceptions import (
    AccountLocked,
    AuthRequired,
    Conflict,
    ErrorCode,
    Forbidden,
    ServiceUnavailable,
    ValidationFailed,
)
from apps.common.ratelimit import email_rate_limit_id, enforce_rate_limit
from apps.common.redis import get_redis, rkey
from apps.common.tasks import publish_on_commit
from apps.common.time import utc_now

logger = logging.getLogger(__name__)

# Rate limits per minute (docs/spec/04-api.md §1)
SIGNUP_RATE_PER_MIN = 20
LOGIN_RATE_PER_MIN = 30
MAIL_RATE_PER_MIN = 5
MAIL_RATE_PER_EMAIL_PER_MIN = 1
RESET_CONFIRM_RATE_PER_MIN = 10
GOOGLE_RATE_PER_MIN = 20

LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_TTL_SEC = 15 * 60
GUEST_TTL_SEC = 3 * 60 * 60
OAUTH_STATE_MAX_LEN = 256
NICKNAME_RETRY_LIMIT = 30

# Atomic INCR-first login lockout reservation (M2):
# Rejects when already at/above max_fail WITHOUT incrementing or evaluating passwords.
_RESERVE_LOGIN_ATTEMPT_SCRIPT = """
local key = KEYS[1]
local max_fail = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])
local cur = tonumber(redis.call('GET', key) or '0')
if cur >= max_fail then
  local rem = redis.call('TTL', key)
  if rem < 1 then
    redis.call('EXPIRE', key, ttl)
    rem = ttl
  end
  return {0, cur, rem}
end
local next_val = redis.call('INCR', key)
if next_val == 1 or next_val >= max_fail then
  redis.call('EXPIRE', key, ttl)
end
local rem = redis.call('TTL', key)
if rem < 1 then
  rem = ttl
end
return {1, next_val, rem}
"""

_NICKNAME_CONSTRAINTS = frozenset(
    {
        "accounts_user_nickname_ci_uniq",
        "accounts_user_nickname_key",
    }
)
_EMAIL_CONSTRAINTS = frozenset(
    {
        "accounts_user_email_ci_uniq",
        "accounts_user_email_key",
    }
)
_SOCIAL_UID_CONSTRAINT = "accounts_socialaccount_provider_uid_uniq"

LOAD_TEST_EMAIL_TEMPLATE = "k6-{index:04d}@loadtest.invalid"
LOAD_TEST_NICKNAME_TEMPLATE = "k6_{index:04d}"


@dataclass(frozen=True)
class IssuedSession:
    user: User
    access_token: str
    expires_in: int
    # None during the 10-second concurrent-refresh grace window: keep existing cookie.
    refresh_token: str | None


@dataclass(frozen=True)
class GuestSession:
    guest_token: str
    guest_id: str
    nickname: str
    expires_at: datetime


@lru_cache(maxsize=1)
def _dummy_password_hash() -> str:
    """Precomputed password hash verified when no local account matches (constant timing)."""
    return make_password(secrets.token_urlsafe(24))


def _auth_fail_key(email: str) -> str:
    return rkey("auth", "fail", email_rate_limit_id(email))


def _google_state_key(state: str) -> str:
    return rkey("auth", "google", "state", state)


def _active_user_by_email(email: str) -> User | None:
    normalized = User.objects.normalize_email(email)
    if not normalized:
        return None
    return (
        User.objects.alias(_lower_email=Lower("email"))
        .filter(_lower_email=normalized, is_active=True, deleted_at__isnull=True)
        .first()
    )


def _nickname_exists(nickname: str, *, exclude_user_id: int | None = None) -> bool:
    qs = User.objects.alias(_lower_nick=Lower("nickname")).filter(_lower_nick=nickname.lower())
    if exclude_user_id is not None:
        qs = qs.exclude(pk=exclude_user_id)
    return qs.exists()


def _constraint_name(exc: IntegrityError) -> str:
    cause = getattr(exc, "__cause__", None)
    diag = getattr(cause, "diag", None)
    name = getattr(diag, "constraint_name", None)
    return name.lower() if isinstance(name, str) else ""


def _map_user_integrity_error(
    exc: IntegrityError,
    *,
    email: str | None = None,
    nickname: str | None = None,
    exclude_user_id: int | None = None,
) -> Conflict:
    cname = _constraint_name(exc)
    if cname in _NICKNAME_CONSTRAINTS:
        return Conflict(code=ErrorCode.NICKNAME_TAKEN, message="이미 사용 중인 닉네임이에요.")
    if cname in _EMAIL_CONSTRAINTS:
        return Conflict(code=ErrorCode.EMAIL_TAKEN, message="이미 가입된 이메일이에요.")

    # Fallback for unit tests/mocks without psycopg diag: check exact constraint names, then DB.
    err_text = str(exc).lower()
    if any(name in err_text for name in _NICKNAME_CONSTRAINTS):
        return Conflict(code=ErrorCode.NICKNAME_TAKEN, message="이미 사용 중인 닉네임이에요.")
    if any(name in err_text for name in _EMAIL_CONSTRAINTS):
        return Conflict(code=ErrorCode.EMAIL_TAKEN, message="이미 가입된 이메일이에요.")
    if nickname and _nickname_exists(nickname, exclude_user_id=exclude_user_id):
        return Conflict(code=ErrorCode.NICKNAME_TAKEN, message="이미 사용 중인 닉네임이에요.")
    if email and _active_user_by_email(email) is not None:
        return Conflict(code=ErrorCode.EMAIL_TAKEN, message="이미 가입된 이메일이에요.")
    return Conflict(code=ErrorCode.INVALID_STATE, message="중복된 계정 정보예요.")


def _issue_session(user: User) -> IssuedSession:
    refresh_token = sessions.create_session(user.id)
    access_token, expires_in = issue_access_token(user)
    return IssuedSession(
        user=user,
        access_token=access_token,
        expires_in=expires_in,
        refresh_token=refresh_token,
    )


def _invalid_token_error() -> ValidationFailed:
    msg = "링크가 만료되었거나 이미 사용되었어요."
    return ValidationFailed(message=msg, details={"token": [msg]})


def get_auth_provider(user: User) -> str:
    if (
        not user.has_usable_password()
        and user.social_accounts.filter(provider=google_oauth.GOOGLE_PROVIDER).exists()
    ):
        return google_oauth.GOOGLE_PROVIDER
    return "local"


def serialize_me(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "nickname": user.nickname,
        "role": user.role,
        "email_verified": user.email_verified_at is not None,
        "auth_provider": get_auth_provider(user),
        "created_at": user.created_at,
    }


def serialize_auth_session(issued: IssuedSession) -> dict[str, Any]:
    return {
        "access_token": issued.access_token,
        "token_type": "Bearer",
        "expires_in": issued.expires_in,
        "user": serialize_me(issued.user),
    }


# --- signup / verification ------------------------------------------------------------------


def signup(
    *,
    email: str,
    password: str,
    nickname: str,
    refresh_cookie: str | None = None,
) -> IssuedSession:
    normalized_email = User.objects.normalize_email(email)
    if _active_user_by_email(normalized_email) is not None:
        raise Conflict(code=ErrorCode.EMAIL_TAKEN, message="이미 가입된 이메일이에요.")
    if _nickname_exists(nickname):
        raise Conflict(code=ErrorCode.NICKNAME_TAKEN, message="이미 사용 중인 닉네임이에요.")

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                email=normalized_email,
                password=password,
                nickname=nickname,
            )
            token = make_verify_email_token(user)
            mail = build_verification_mail(normalized_email, user.nickname, token)
            publish_on_commit(
                send_email_task,
                to=mail.to,
                subject=mail.subject,
                text=mail.text,
                html=mail.html,
                kind="verify",
            )
    except IntegrityError as exc:
        raise _map_user_integrity_error(
            exc,
            email=normalized_email,
            nickname=nickname,
        ) from exc

    sessions.revoke_session_by_token(refresh_cookie)
    issued = _issue_session(user)
    logger.info("signup user_id=%s", user.id)
    return issued


def verify_email(*, token: str) -> User:
    parsed = parse_compound_token(token)
    if parsed is None:
        raise _invalid_token_error()
    user_id, django_token = parsed
    user = User.objects.filter(pk=user_id, is_active=True, deleted_at__isnull=True).first()
    if user is None or user.email_verified_at is not None:
        raise _invalid_token_error()
    if not email_verification_token_generator.check_token(user, django_token):
        raise _invalid_token_error()

    user.email_verified_at = utc_now()
    user.save(update_fields=["email_verified_at", "updated_at"])
    logger.info("email verified user_id=%s", user.id)
    return user


def prepare_auth_email(*, kind: str, email: str) -> MailMessage | None:
    """Resolve user eligibility inside the async task so HTTP responses leak no timing (L11)."""
    normalized_email = User.objects.normalize_email(email)
    user = _active_user_by_email(normalized_email)
    if user is None or not user.has_usable_password() or not user.email:
        return None
    if kind == "verify_resend":
        if user.email_verified_at is not None:
            return None
        token = make_verify_email_token(user)
        logger.info("verification mail prepared user_id=%s", user.id)
        return build_verification_mail(user.email, user.nickname, token)
    if kind == "password_reset":
        token = make_password_reset_token(user)
        logger.info("password reset mail prepared user_id=%s", user.id)
        return build_password_reset_mail(user.email, user.nickname, token)
    return None


def resend_verification_email(*, email: str) -> None:
    normalized_email = User.objects.normalize_email(email)
    enforce_rate_limit(
        "verify_resend_email",
        email_rate_limit_id(normalized_email),
        MAIL_RATE_PER_EMAIL_PER_MIN,
    )
    publish_on_commit(
        dispatch_auth_email_task,
        kind="verify_resend",
        email=normalized_email,
    )


# --- password reset -------------------------------------------------------------------------


def request_password_reset(*, email: str) -> None:
    normalized_email = User.objects.normalize_email(email)
    enforce_rate_limit(
        "password_forgot_email",
        email_rate_limit_id(normalized_email),
        MAIL_RATE_PER_EMAIL_PER_MIN,
    )
    publish_on_commit(
        dispatch_auth_email_task,
        kind="password_reset",
        email=normalized_email,
    )


def confirm_password_reset(*, token: str, new_password: str) -> None:
    parsed = parse_compound_token(token)
    if parsed is None:
        raise _invalid_token_error()
    user_id, django_token = parsed
    user = User.objects.filter(pk=user_id, is_active=True, deleted_at__isnull=True).first()
    if user is None or not user.has_usable_password() or not user.email:
        raise _invalid_token_error()
    if not default_token_generator.check_token(user, django_token):
        raise _invalid_token_error()

    email_for_unlock = user.email
    with transaction.atomic():
        user.set_password(new_password)
        if user.email_verified_at is None:
            user.email_verified_at = utc_now()
        user.save(update_fields=["password", "email_verified_at", "updated_at"])

    get_redis().delete(_auth_fail_key(email_for_unlock))
    revoked = sessions.revoke_all_sessions(user.id)
    logger.info("password reset user_id=%s revoked_sessions=%s", user.id, revoked)


# --- login / refresh / logout ---------------------------------------------------------------


def login(
    *,
    email: str,
    password: str,
    refresh_cookie: str | None = None,
) -> IssuedSession:
    normalized_email = User.objects.normalize_email(email)
    client = get_redis()
    fail_key = _auth_fail_key(normalized_email)

    # M2: Atomically reserve an attempt BEFORE password verification.
    allowed, attempt_count, retry_after = client.eval(
        _RESERVE_LOGIN_ATTEMPT_SCRIPT,
        1,
        fail_key,
        str(LOGIN_MAX_FAILURES),
        str(LOGIN_LOCK_TTL_SEC),
    )
    if int(allowed) == 0:
        raise AccountLocked(retry_after=max(1, int(retry_after)))

    user = _active_user_by_email(normalized_email)
    is_local = user is not None and user.has_usable_password()
    if is_local and user is not None:
        password_ok = user.check_password(password)
    else:
        check_password(password, _dummy_password_hash())
        password_ok = False

    if not is_local or not password_ok or user is None:
        if int(attempt_count) >= LOGIN_MAX_FAILURES:
            logger.info("login locked failures=%s", attempt_count)
            raise AccountLocked(retry_after=max(1, int(retry_after)))
        raise AuthRequired(
            code=ErrorCode.AUTH_INVALID_CREDENTIALS,
            message="이메일 또는 비밀번호가 맞지 않아요.",
        )

    client.delete(fail_key)
    user.last_login = utc_now()
    user.save(update_fields=["last_login", "updated_at"])

    sessions.revoke_session_by_token(refresh_cookie)
    issued = _issue_session(user)
    logger.info("login user_id=%s", user.id)
    return issued


def refresh_session(*, refresh_cookie: str | None) -> IssuedSession:
    result = sessions.rotate_session(refresh_cookie)
    if result.outcome in {sessions.RotateOutcome.MISSING, sessions.RotateOutcome.REUSED}:
        if result.outcome is sessions.RotateOutcome.REUSED:
            logger.warning(
                "refresh reuse detected user_id=%s all sessions revoked",
                result.user_id,
            )
        raise AuthRequired(code=ErrorCode.AUTH_REQUIRED, message="다시 로그인해 주세요.")

    if result.user_id is None:
        raise AuthRequired(code=ErrorCode.AUTH_REQUIRED, message="다시 로그인해 주세요.")

    user = User.objects.filter(pk=result.user_id, is_active=True, deleted_at__isnull=True).first()
    if user is None:
        sessions.revoke_all_sessions(result.user_id)
        raise AuthRequired(code=ErrorCode.AUTH_REQUIRED, message="다시 로그인해 주세요.")

    access_token, expires_in = issue_access_token(user)
    return IssuedSession(
        user=user,
        access_token=access_token,
        expires_in=expires_in,
        refresh_token=result.new_refresh_token,
    )


def logout_session(*, refresh_cookie: str | None) -> None:
    sessions.revoke_session_by_token(refresh_cookie)


# --- Google OAuth (Authorization Code + PKCE, D58) -----------------------------------------


def start_google_login() -> tuple[str, str]:
    if not google_oauth.google_configured():
        raise ServiceUnavailable(
            code=ErrorCode.SERVICE_UNAVAILABLE,
            message="Google 로그인이 아직 설정되지 않았어요.",
        )
    authorize_url, state, verifier = google_oauth.build_authorization()
    get_redis().set(_google_state_key(state), verifier, ex=OAUTH_STATE_TTL_SEC)
    return authorize_url, state


def _create_google_user(profile: google_oauth.GoogleProfile) -> tuple[User, bool]:
    base = google_oauth.base_nickname_from_profile(profile.name)
    now = utc_now()
    for attempt in range(NICKNAME_RETRY_LIMIT):
        if attempt == 0:
            candidate = base
        elif attempt < 20:
            candidate = google_oauth.numbered_nickname(base, attempt)
        else:
            candidate = f"연구원{secrets.randbelow(9000) + 1000}"

        if _nickname_exists(candidate):
            continue

        try:
            with transaction.atomic():
                user = User(
                    email=profile.email,
                    nickname=candidate,
                    email_verified_at=now,
                    last_login=now,
                )
                user.set_unusable_password()
                user.save()
                SocialAccount.objects.create(
                    provider=google_oauth.GOOGLE_PROVIDER,
                    uid=profile.sub,
                    user=user,
                    email=profile.email,
                )
                return user, True
        except IntegrityError as exc:
            cname = _constraint_name(exc)
            err_text = str(exc).lower()
            # L5: Concurrent Google signups for the same (provider, uid) resolve to login.
            if cname == _SOCIAL_UID_CONSTRAINT or _SOCIAL_UID_CONSTRAINT in err_text:
                existing = (
                    SocialAccount.objects.select_related("user")
                    .filter(provider=google_oauth.GOOGLE_PROVIDER, uid=profile.sub)
                    .first()
                )
                if existing is not None and existing.user.deleted_at is None:
                    if not existing.user.is_active:
                        raise Forbidden(
                            code=ErrorCode.FORBIDDEN,
                            message="이용이 정지된 계정이에요.",
                        ) from exc
                    return existing.user, False
            if cname in _NICKNAME_CONSTRAINTS or any(
                name in err_text for name in _NICKNAME_CONSTRAINTS
            ):
                continue
            if cname in _EMAIL_CONSTRAINTS or any(name in err_text for name in _EMAIL_CONSTRAINTS):
                raise Conflict(
                    code=ErrorCode.EMAIL_TAKEN,
                    message="이미 가입된 이메일이에요. 이메일 로그인을 이용해 주세요.",
                ) from exc
            raise

    raise ServiceUnavailable(
        code=ErrorCode.SERVICE_UNAVAILABLE,
        message="계정 생성 중 일시적인 오류가 발생했어요. 다시 시도해 주세요.",
    )


def complete_google_login(
    *,
    code: str,
    state: str,
    state_cookie: str | None,
    refresh_cookie: str | None = None,
) -> tuple[IssuedSession, bool]:
    if not google_oauth.google_configured():
        raise ServiceUnavailable(
            code=ErrorCode.SERVICE_UNAVAILABLE,
            message="Google 로그인이 아직 설정되지 않았어요.",
        )
    if (
        not state
        or not state_cookie
        or len(state) > OAUTH_STATE_MAX_LEN
        or not hmac.compare_digest(state.encode("utf-8"), state_cookie.encode("utf-8"))
    ):
        raise ValidationFailed(
            message="Google 인증 상태가 일치하지 않아요.",
            details={"state": ["Google 인증 상태가 일치하지 않아요."]},
        )

    verifier = get_redis().getdel(_google_state_key(state))
    if not verifier:
        raise ValidationFailed(
            message="Google 인증 상태가 만료되었거나 이미 사용되었어요.",
            details={"state": ["Google 인증 상태가 만료되었거나 이미 사용되었어요."]},
        )

    profile = google_oauth.exchange_code(code, verifier)
    # M4: Reject unverified Google emails before creating or logging into any account.
    if not profile.email_verified:
        raise Forbidden(
            code=ErrorCode.FORBIDDEN,
            message="이메일 인증이 된 Google 계정만 사용할 수 있어요.",
        )

    now = utc_now()
    created = False

    social = (
        SocialAccount.objects.select_related("user")
        .filter(provider=google_oauth.GOOGLE_PROVIDER, uid=profile.sub)
        .first()
    )
    user: User | None = None
    if social is not None:
        # L4: Only delete SocialAccount when soft-deleted; suspended accounts receive 403.
        if social.user.deleted_at is not None:
            social.delete()
        elif not social.user.is_active:
            raise Forbidden(
                code=ErrorCode.FORBIDDEN,
                message="이용이 정지된 계정이에요.",
            )
        else:
            user = social.user

    if user is None:
        # D55: Never auto-link to an existing local account with the same email -> 409 EMAIL_TAKEN.
        if profile.email and _active_user_by_email(profile.email) is not None:
            raise Conflict(
                code=ErrorCode.EMAIL_TAKEN,
                message="이미 가입된 이메일이에요. 이메일 로그인을 이용해 주세요.",
            )
        user, created = _create_google_user(profile)
        if created:
            logger.info("google signup user_id=%s", user.id)
        else:
            logger.info("google login user_id=%s", user.id)
    else:
        update_fields = ["last_login", "updated_at"]
        user.last_login = now
        if user.email_verified_at is None:
            user.email_verified_at = now
            update_fields.append("email_verified_at")
        user.save(update_fields=update_fields)
        logger.info("google login user_id=%s", user.id)

    sessions.revoke_session_by_token(refresh_cookie)
    issued = _issue_session(user)
    return issued, created


# --- guest / load test ----------------------------------------------------------------------


def issue_guest_session(*, nickname: str) -> GuestSession:
    token = secrets.token_urlsafe(32)
    guest_id = str(uuid4())
    now = utc_now()
    key = rkey("guest", token)

    client = get_redis()
    pipe = client.pipeline(transaction=True)
    pipe.hset(
        key,
        mapping={
            "guest_id": guest_id,
            "nickname": nickname,
            "created_at": now.isoformat(),
        },
    )
    pipe.expire(key, GUEST_TTL_SEC)
    pipe.execute()

    return GuestSession(
        guest_token=token,
        guest_id=guest_id,
        nickname=nickname,
        expires_at=now + timedelta(seconds=GUEST_TTL_SEC),
    )


def issue_test_tokens(
    *,
    count: int,
    email_verified: bool,
    ttl_minutes: int,
) -> tuple[int, list[dict[str, Any]]]:
    ttl_sec = ttl_minutes * 60
    verified_at = utc_now() if email_verified else None
    tokens: list[dict[str, Any]] = []

    for index in range(1, count + 1):
        email = LOAD_TEST_EMAIL_TEMPLATE.format(index=index)
        nickname = LOAD_TEST_NICKNAME_TEMPLATE.format(index=index)
        user = _active_user_by_email(email)
        if user is None:
            user = User(
                email=email,
                nickname=nickname,
                email_verified_at=verified_at,
            )
            user.set_unusable_password()
            user.save()
        elif (user.email_verified_at is not None) != email_verified:
            user.email_verified_at = verified_at
            user.save(update_fields=["email_verified_at", "updated_at"])

        access_token, _ = issue_access_token(user, lifetime_sec=ttl_sec)
        tokens.append({"user_id": user.id, "access_token": access_token})

    logger.info("load-test tokens issued count=%s", len(tokens))
    return ttl_sec, tokens


# --- /me ------------------------------------------------------------------------------------


def update_me_nickname(*, user: User, nickname: str) -> User:
    try:
        normalized = validate_nickname(nickname)
    except ValueError as exc:
        raise ValidationFailed(details={"nickname": [str(exc)]}) from exc

    if _nickname_exists(normalized, exclude_user_id=user.id):
        raise Conflict(code=ErrorCode.NICKNAME_TAKEN, message="이미 사용 중인 닉네임이에요.")

    try:
        with transaction.atomic():
            user.nickname = normalized
            user.save(update_fields=["nickname", "updated_at"])
    except IntegrityError as exc:
        raise _map_user_integrity_error(
            exc,
            nickname=normalized,
            exclude_user_id=user.id,
        ) from exc

    return user


def delete_me(*, user: User) -> None:
    """Revoke Redis sessions first (M3), then soft-delete user keeping nickname reserved (L12)."""
    previous_email = user.email
    revoked = sessions.revoke_all_sessions(user.id)
    if previous_email:
        get_redis().delete(_auth_fail_key(previous_email))

    now = utc_now()
    with transaction.atomic():
        user.deleted_at = now
        user.is_active = False
        user.email = None
        user.set_unusable_password()
        user.save(update_fields=["deleted_at", "is_active", "email", "password", "updated_at"])
        user.social_accounts.all().delete()

    logger.info("account deleted user_id=%s revoked_sessions=%s", user.id, revoked)

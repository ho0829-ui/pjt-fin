"""Core API services module for the `auth` domain (docs/ownership.md).

Security rules (services/core/CLAUDE.md, handoff §5):
- never log tokens, passwords or codes; log user ids and short reason labels only
- resend / forgot answer identically whatever the account state (work runs after the response)
- login: ``auth:fail:{email}`` 5 failures / 15 min -> 423, applied to unknown emails too, and a
  dummy Argon2 verify when no local account matches (same timing)
"""

import hmac
import logging
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.mail import MailMessage, MailSender
from app.mail.templates import (
    RESET_PASSWORD_PATH,
    VERIFY_EMAIL_PATH,
    password_reset_mail,
    verification_mail,
)
from app.repositories import auth as auth_repo
from app.schemas.auth import GuestSession, SignupRequest
from app.security import sessions
from app.security.google_oauth import (
    GoogleClientFactory,
    GoogleLoginError,
    build_authorization,
    exchange_code,
    google_configured,
    nickname_from_profile,
)
from app.security.passwords import hash_password, needs_rehash, verify_password
from app.security.tokens import (
    decode_refresh_token,
    issue_access_token,
    issue_refresh_token,
)
from app.security.web import site_url
from campus_common import AppError, ErrorCode, enforce_rate_limit, get_session_factory
from campus_common.models import User
from campus_common.redis import (
    AUTH_FAIL_TTL_SEC,
    AUTH_OAUTH_TTL_SEC,
    AUTH_RESET_TTL_SEC,
    AUTH_VERIFY_TTL_SEC,
    GUEST_TTL_SEC,
    auth_fail_key,
    auth_oauth_key,
    auth_reset_key,
    auth_verify_key,
    get_redis,
    guest_key,
    token_digest,
)

logger = logging.getLogger(__name__)

# Request limits per client IP per minute (rl:{scope}:{ip}); guest is GUEST_RATE_LIMIT_PER_MIN.
LOGIN_RATE_PER_MIN = 30
SIGNUP_RATE_PER_MIN = 20
MAIL_RATE_PER_MIN = 5
RESET_RATE_PER_MIN = 10
# Each start stores a 10-minute Redis key and each callback calls Google: cap both per IP.
GOOGLE_RATE_PER_MIN = 20
# Same address at most once a minute, applied whether or not the account exists.
MAIL_RATE_PER_EMAIL_PER_MIN = 1

LOGIN_MAX_FAILURES = 5
ONE_TIME_TOKEN_BYTES = 32
OAUTH_STATE_MAX_LEN = 256

LOAD_TEST_EMAIL = "k6-{index:04d}@loadtest.invalid"
# Not an Argon2 hash: verify always fails, so load-test users can never log in.
LOAD_TEST_PASSWORD_PLACEHOLDER = "!load-test-account"

GOOGLE_DONE_PATH = "/auth/google/done"
GOOGLE_ERROR_QUERY = "?error=AUTH_REQUIRED"


@dataclass(frozen=True)
class IssuedSession:
    user: User
    access_token: str
    expires_in: int
    # None during the concurrent-refresh grace window: keep the cookie already set.
    refresh_token: str | None


# --- helpers -------------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(UTC)


def _invalid_token_error() -> AppError:
    message = "링크가 만료되었거나 이미 사용되었어요."
    return AppError(
        ErrorCode.VALIDATION_FAILED,
        400,
        message,
        details={"errors": [{"loc": ["body", "token"], "msg": message, "type": "token_invalid"}]},
    )


def _refresh_required() -> AppError:
    return AppError(ErrorCode.AUTH_REQUIRED, 401, "다시 로그인해 주세요.")


def _locked_error(retry_after_sec: int) -> AppError:
    minutes = max(1, (retry_after_sec + 59) // 60)
    return AppError(
        ErrorCode.ACCOUNT_LOCKED,
        423,
        f"로그인에 여러 번 실패해 잠시 잠겼어요. {minutes}분 뒤에 다시 시도해 주세요.",
        details={"retry_after_sec": retry_after_sec},
        headers={"Retry-After": str(retry_after_sec)},
    )


def _invalid_credentials() -> AppError:
    return AppError(
        ErrorCode.AUTH_INVALID_CREDENTIALS,
        401,
        "이메일 또는 비밀번호가 맞지 않아요.",
    )


def _new_one_time_token() -> str:
    return secrets.token_urlsafe(ONE_TIME_TOKEN_BYTES)


def verify_link(token: str) -> str:
    return site_url(f"{VERIFY_EMAIL_PATH}#token={token}")


def reset_link(token: str) -> str:
    return site_url(f"{RESET_PASSWORD_PATH}#token={token}")


def google_done_url(*, failed: bool = False) -> str:
    return site_url(GOOGLE_DONE_PATH + (GOOGLE_ERROR_QUERY if failed else ""))


async def _issue_session(redis: Redis, user: User) -> IssuedSession:
    sid, jti = await sessions.create_session(redis, user.id)
    access_token, expires_in = issue_access_token(user.id)
    return IssuedSession(
        user=user,
        access_token=access_token,
        expires_in=expires_in,
        refresh_token=issue_refresh_token(user.id, sid, jti),
    )


async def _revoke_cookie_session(redis: Redis, refresh_cookie: str | None) -> None:
    """A browser that logs in again drops the session its previous cookie pointed to."""
    claims = decode_refresh_token(refresh_cookie, verify_exp=False)
    if claims is not None:
        await sessions.revoke_session(redis, claims.sid, owner_id=claims.user_id)


async def send_mail_safely(mailer: MailSender, message: MailMessage, kind: str) -> None:
    """Background mail send. Failures are logged without the address, link or token."""
    try:
        await mailer.send(message)
    except Exception as exc:  # background task must never raise
        logger.warning("mail send failed kind=%s error=%s", kind, type(exc).__name__)


async def enforce_mail_rate_limit(redis: Redis, scope: str, email: str) -> None:
    """Per-address limit (hashed address as id), identical for unknown addresses."""
    await enforce_rate_limit(redis, scope, token_digest(email)[:32], MAIL_RATE_PER_EMAIL_PER_MIN)


# --- signup / verification -----------------------------------------------------------------


async def signup(
    session: AsyncSession,
    redis: Redis,
    data: SignupRequest,
    *,
    refresh_cookie: str | None,
) -> tuple[IssuedSession, MailMessage]:
    """Create a local account, log it in (201 + cookie) and prepare the verification mail."""
    if await auth_repo.get_active_local_user_by_email(session, data.email) is not None:
        raise AppError(ErrorCode.EMAIL_TAKEN, 409, "이미 가입된 이메일이에요.")
    password_hash = await hash_password(data.password)
    try:
        user = await auth_repo.create_local_user(
            session, email=data.email, password_hash=password_hash, nickname=data.nickname
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise AppError(ErrorCode.EMAIL_TAKEN, 409, "이미 가입된 이메일이에요.") from exc

    token = _new_one_time_token()
    await redis.set(auth_verify_key(token), str(user.id), ex=AUTH_VERIFY_TTL_SEC)
    mail = verification_mail(data.email, user.nickname, verify_link(token))

    await _revoke_cookie_session(redis, refresh_cookie)
    issued = await _issue_session(redis, user)
    logger.info("signup user_id=%s", user.id)
    return issued, mail


async def verify_email(session: AsyncSession, redis: Redis, token: str) -> User:
    raw_user_id = await redis.getdel(auth_verify_key(token))
    user = None
    if raw_user_id and raw_user_id.isdigit():
        user = await auth_repo.get_active_user(session, int(raw_user_id))
    if user is None:
        raise _invalid_token_error()
    await auth_repo.mark_email_verified(session, user, now=_now())
    await session.commit()
    logger.info("email verified user_id=%s", user.id)
    return user


async def process_verification_resend(email: str, mailer: MailSender) -> None:
    """Runs after the 202 response: unverified active local accounts get a new link."""
    try:
        async with get_session_factory()() as session:
            user = await auth_repo.get_active_local_user_by_email(session, email)
            if user is None or user.email_verified_at is not None or user.email is None:
                return
            token = _new_one_time_token()
            await get_redis().set(auth_verify_key(token), str(user.id), ex=AUTH_VERIFY_TTL_SEC)
            message = verification_mail(user.email, user.nickname, verify_link(token))
            user_id = user.id
    except Exception as exc:  # background task must never raise
        logger.warning("verification resend failed error=%s", type(exc).__name__)
        return
    await send_mail_safely(mailer, message, "verify")
    logger.info("verification mail resent user_id=%s", user_id)


# --- password ------------------------------------------------------------------------------


async def process_password_forgot(email: str, mailer: MailSender) -> None:
    """Runs after the 202 response: active local accounts get a 30-minute reset link."""
    try:
        async with get_session_factory()() as session:
            user = await auth_repo.get_active_local_user_by_email(session, email)
            if user is None or user.email is None:
                return
            token = _new_one_time_token()
            await get_redis().set(auth_reset_key(token), str(user.id), ex=AUTH_RESET_TTL_SEC)
            message = password_reset_mail(user.email, user.nickname, reset_link(token))
            user_id = user.id
    except Exception as exc:  # background task must never raise
        logger.warning("password forgot failed error=%s", type(exc).__name__)
        return
    await send_mail_safely(mailer, message, "reset")
    logger.info("password reset mail sent user_id=%s", user_id)


async def reset_password(
    session: AsyncSession,
    redis: Redis,
    token: str,
    new_password: str,
) -> None:
    """Consume the reset token, set the password, unlock, and revoke every session.

    The password rule is checked by the schema first, so a weak password never burns the token.
    Proving mailbox ownership also verifies the email.
    """
    password_hash = await hash_password(new_password)
    raw_user_id = await redis.getdel(auth_reset_key(token))
    user = None
    if raw_user_id and raw_user_id.isdigit():
        user = await auth_repo.get_active_user(session, int(raw_user_id))
    if user is None or user.password_hash is None or user.email is None:
        raise _invalid_token_error()
    await auth_repo.set_password_hash(session, user, password_hash)
    await auth_repo.mark_email_verified(session, user, now=_now())
    await session.commit()
    await redis.delete(auth_fail_key(user.email))
    revoked = await sessions.revoke_all_sessions(redis, user.id)
    logger.info("password reset user_id=%s revoked_sessions=%s", user.id, revoked)


# --- login / refresh / logout --------------------------------------------------------------


async def login(
    session: AsyncSession,
    redis: Redis,
    email: str,
    password: str,
    *,
    refresh_cookie: str | None,
) -> IssuedSession:
    fail_key = auth_fail_key(email)
    failures = int(await redis.get(fail_key) or 0)
    if failures >= LOGIN_MAX_FAILURES:
        raise _locked_error(max(1, await redis.ttl(fail_key)))

    user = await auth_repo.get_active_local_user_by_email(session, email)
    password_ok = await verify_password(user.password_hash if user else None, password)
    if user is None or not password_ok:
        failures = await redis.incr(fail_key)
        await redis.expire(fail_key, AUTH_FAIL_TTL_SEC, nx=True)
        if failures >= LOGIN_MAX_FAILURES:
            # The lock lasts 15 minutes from the failure that triggered it.
            await redis.expire(fail_key, AUTH_FAIL_TTL_SEC)
            logger.info("login locked failures=%s", failures)
            raise _locked_error(AUTH_FAIL_TTL_SEC)
        raise _invalid_credentials()

    await redis.delete(fail_key)
    if user.password_hash is not None and needs_rehash(user.password_hash):
        await auth_repo.set_password_hash(session, user, await hash_password(password))
    await auth_repo.touch_last_login(session, user, now=_now())
    await session.commit()

    await _revoke_cookie_session(redis, refresh_cookie)
    issued = await _issue_session(redis, user)
    logger.info("login user_id=%s", user.id)
    return issued


async def refresh(session: AsyncSession, redis: Redis, refresh_cookie: str | None) -> IssuedSession:
    claims = decode_refresh_token(refresh_cookie)
    if claims is None:
        raise _refresh_required()

    result = await sessions.rotate_session(redis, claims.sid, claims.jti)
    if result.outcome is sessions.RotateOutcome.MISSING:
        raise _refresh_required()
    if result.outcome is sessions.RotateOutcome.REUSED:
        logger.warning("refresh token reuse detected user_id=%s session revoked", result.user_id)
        raise _refresh_required()
    if result.user_id != claims.user_id:
        await sessions.revoke_session(redis, claims.sid)
        raise _refresh_required()

    user = await auth_repo.get_active_user(session, claims.user_id)
    if user is None:
        await sessions.revoke_all_sessions(redis, claims.user_id)
        raise _refresh_required()

    access_token, expires_in = issue_access_token(user.id)
    new_refresh = (
        issue_refresh_token(user.id, claims.sid, result.new_jti)
        if result.outcome is sessions.RotateOutcome.ROTATED and result.new_jti
        else None
    )
    return IssuedSession(
        user=user,
        access_token=access_token,
        expires_in=expires_in,
        refresh_token=new_refresh,
    )


async def logout(redis: Redis, refresh_cookie: str | None) -> None:
    """Idempotent: revoke the cookie's session when it is valid, otherwise do nothing."""
    await _revoke_cookie_session(redis, refresh_cookie)


# --- Google ----------------------------------------------------------------------------------


async def start_google_login(redis: Redis, factory: GoogleClientFactory) -> tuple[str, str]:
    """Return ``(authorization_url, state)``; the verifier stays server-side in Redis."""
    if not google_configured():
        logger.warning("google login unavailable reason=not_configured")
        raise GoogleLoginError("not_configured")
    url, state, verifier = await build_authorization(factory)
    await redis.set(auth_oauth_key(state), verifier, ex=AUTH_OAUTH_TTL_SEC)
    return url, state


async def complete_google_login(
    session: AsyncSession,
    redis: Redis,
    factory: GoogleClientFactory,
    *,
    code: str | None,
    state: str | None,
    state_cookie: str | None,
    error: str | None,
    refresh_cookie: str | None,
) -> IssuedSession:
    try:
        return await _complete_google_login(
            session,
            redis,
            factory,
            code=code,
            state=state,
            state_cookie=state_cookie,
            error=error,
            refresh_cookie=refresh_cookie,
        )
    except GoogleLoginError as exc:
        logger.warning("google login failed reason=%s", exc.reason)
        raise


async def _complete_google_login(
    session: AsyncSession,
    redis: Redis,
    factory: GoogleClientFactory,
    *,
    code: str | None,
    state: str | None,
    state_cookie: str | None,
    error: str | None,
    refresh_cookie: str | None,
) -> IssuedSession:
    if error:
        raise GoogleLoginError("provider_error")
    if not code or not state or not state_cookie or len(state) > OAUTH_STATE_MAX_LEN:
        raise GoogleLoginError("missing_params")
    if not hmac.compare_digest(state.encode(), state_cookie.encode()):
        raise GoogleLoginError("state_mismatch")
    verifier = await redis.getdel(auth_oauth_key(state))
    if not verifier:
        raise GoogleLoginError("state_unknown_or_used")

    profile = await exchange_code(factory, code, verifier)
    now = _now()
    user: User | None = None
    account = await auth_repo.get_oauth_account(session, auth_repo.GOOGLE_PROVIDER, profile.sub)
    if account is not None:
        user = await auth_repo.get_active_user(session, account.user_id)
        if user is None:
            await auth_repo.delete_oauth_account(session, account)
    if user is None:
        user = await auth_repo.create_oauth_user(
            session,
            provider=auth_repo.GOOGLE_PROVIDER,
            provider_user_id=profile.sub,
            email=profile.email,
            nickname=nickname_from_profile(profile.name),
            email_verified_at=now if profile.email_verified else None,
        )
        logger.info("google signup user_id=%s email_verified=%s", user.id, profile.email_verified)
    elif profile.email_verified:
        await auth_repo.mark_email_verified(session, user, now=now)
    await auth_repo.touch_last_login(session, user, now=now)
    await session.commit()

    await _revoke_cookie_session(redis, refresh_cookie)
    issued = await _issue_session(redis, user)
    logger.info("google login user_id=%s", user.id)
    return issued


# --- guest / load test -----------------------------------------------------------------------


async def issue_guest(redis: Redis, nickname: str) -> GuestSession:
    token = _new_one_time_token()
    guest_id = uuid4()
    now = _now()
    key = guest_key(token)
    async with redis.pipeline(transaction=True) as pipe:
        pipe.hset(
            key,
            mapping={
                "guest_id": str(guest_id),
                "nickname": nickname,
                "created_at": now.isoformat(),
            },
        )
        pipe.expire(key, GUEST_TTL_SEC)
        await pipe.execute()
    return GuestSession(
        guest_token=token,
        guest_id=guest_id,
        nickname=nickname,
        expires_at=now + timedelta(seconds=GUEST_TTL_SEC),
    )


async def issue_load_test_tokens(
    session: AsyncSession,
    *,
    count: int,
    email_verified: bool,
    ttl_minutes: int,
) -> tuple[int, list[tuple[int, str]]]:
    """``ENV=test`` only: create-or-reuse ``count`` users and mint access tokens for k6."""
    emails = [LOAD_TEST_EMAIL.format(index=index) for index in range(1, count + 1)]
    user_ids = await auth_repo.upsert_load_test_users(
        session,
        emails=emails,
        placeholder_hash=LOAD_TEST_PASSWORD_PLACEHOLDER,
        email_verified_at=_now() if email_verified else None,
    )
    await session.commit()
    ttl_sec = ttl_minutes * 60
    tokens = [(user_id, issue_access_token(user_id, ttl_sec=ttl_sec)[0]) for user_id in user_ids]
    logger.info("load-test tokens issued count=%s", len(tokens))
    return ttl_sec, tokens

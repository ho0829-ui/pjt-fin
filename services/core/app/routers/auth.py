"""Core API router for the `auth` domain (docs/ownership.md).

``/auth/test-token`` exists only when ``ENV=test``: :func:`build_router` adds it at import time,
so main.py (which includes ``router``) stays untouched and prod never registers the route.
"""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Query, Response
from fastapi.responses import RedirectResponse
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.mail import MailSender, get_mail_sender
from app.schemas.auth import (
    Accepted,
    AcceptedResponse,
    AuthSession,
    AuthSessionResponse,
    EmailRequest,
    GuestRequest,
    GuestSessionResponse,
    LoginRequest,
    PasswordResetResponse,
    PasswordResetResult,
    ResetPasswordRequest,
    SignupRequest,
    TokenBatch,
    TokenBatchItem,
    TokenBatchRequest,
    TokenBatchResponse,
    VerifyEmailRequest,
    VerifyEmailResponse,
    VerifyEmailResult,
)
from app.schemas.me import Me
from app.security.google_oauth import (
    GoogleClientFactory,
    GoogleLoginError,
    get_google_client_factory,
)
from app.security.web import (
    OAUTH_STATE_COOKIE,
    REFRESH_COOKIE,
    clear_oauth_state_cookie,
    clear_refresh_cookie,
    clear_refresh_cookie_headers,
    require_same_origin,
    set_oauth_state_cookie,
    set_refresh_cookie,
)
from app.services import auth as auth_service
from campus_common import AppError, get_session, get_settings, ip_rate_limit
from campus_common.auth import require_internal_token
from campus_common.redis import get_redis

SessionDep = Annotated[AsyncSession, Depends(get_session)]
RedisDep = Annotated[Redis, Depends(get_redis)]
MailerDep = Annotated[MailSender, Depends(get_mail_sender)]
GoogleFactoryDep = Annotated[GoogleClientFactory, Depends(get_google_client_factory)]
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]
OAuthStateCookie = Annotated[str | None, Cookie(alias=OAUTH_STATE_COOKIE)]

public_router = APIRouter(tags=["auth"])
test_only_router = APIRouter(tags=["auth"])


def _session_body(issued: auth_service.IssuedSession, response: Response) -> AuthSessionResponse:
    response.headers["Cache-Control"] = "no-store"
    if issued.refresh_token is not None:
        set_refresh_cookie(response, issued.refresh_token)
    return AuthSessionResponse(
        data=AuthSession(
            access_token=issued.access_token,
            expires_in=issued.expires_in,
            user=Me.from_user(issued.user),
        )
    )


@public_router.post(
    "/auth/signup",
    status_code=201,
    response_model=AuthSessionResponse,
    dependencies=[Depends(ip_rate_limit("signup", auth_service.SIGNUP_RATE_PER_MIN))],
)
async def signup(
    body: SignupRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    session: SessionDep,
    redis: RedisDep,
    mailer: MailerDep,
    refresh_token: RefreshCookie = None,
) -> AuthSessionResponse:
    issued, mail = await auth_service.signup(session, redis, body, refresh_cookie=refresh_token)
    background_tasks.add_task(auth_service.send_mail_safely, mailer, mail, "verify")
    return _session_body(issued, response)


@public_router.post("/auth/verify-email", response_model=VerifyEmailResponse)
async def verify_email(
    body: VerifyEmailRequest,
    session: SessionDep,
    redis: RedisDep,
) -> VerifyEmailResponse:
    user = await auth_service.verify_email(session, redis, body.token)
    return VerifyEmailResponse(data=VerifyEmailResult(user=Me.from_user(user)))


@public_router.post(
    "/auth/verify-email/resend",
    status_code=202,
    response_model=AcceptedResponse,
    dependencies=[Depends(ip_rate_limit("verify_resend", auth_service.MAIL_RATE_PER_MIN))],
)
async def resend_verification(
    body: EmailRequest,
    background_tasks: BackgroundTasks,
    redis: RedisDep,
    mailer: MailerDep,
) -> AcceptedResponse:
    await auth_service.enforce_mail_rate_limit(redis, "verify_resend_email", body.email)
    background_tasks.add_task(auth_service.process_verification_resend, body.email, mailer)
    return AcceptedResponse(data=Accepted())


@public_router.post(
    "/auth/login",
    response_model=AuthSessionResponse,
    dependencies=[Depends(ip_rate_limit("login", auth_service.LOGIN_RATE_PER_MIN))],
)
async def login(
    body: LoginRequest,
    response: Response,
    session: SessionDep,
    redis: RedisDep,
    refresh_token: RefreshCookie = None,
) -> AuthSessionResponse:
    issued = await auth_service.login(
        session, redis, body.email, body.password, refresh_cookie=refresh_token
    )
    return _session_body(issued, response)


@public_router.get(
    "/auth/google/start",
    status_code=302,
    response_class=RedirectResponse,
    dependencies=[Depends(ip_rate_limit("google_start", auth_service.GOOGLE_RATE_PER_MIN))],
)
async def google_start(redis: RedisDep, factory: GoogleFactoryDep) -> RedirectResponse:
    try:
        url, state = await auth_service.start_google_login(redis, factory)
    except GoogleLoginError:
        return RedirectResponse(auth_service.google_done_url(failed=True), status_code=302)
    redirect = RedirectResponse(url, status_code=302)
    set_oauth_state_cookie(redirect, state)
    return redirect


@public_router.get(
    "/auth/google/callback",
    status_code=302,
    response_class=RedirectResponse,
    dependencies=[Depends(ip_rate_limit("google_callback", auth_service.GOOGLE_RATE_PER_MIN))],
)
async def google_callback(
    session: SessionDep,
    redis: RedisDep,
    factory: GoogleFactoryDep,
    code: Annotated[str | None, Query()] = None,
    state: Annotated[str | None, Query()] = None,
    error: Annotated[str | None, Query()] = None,
    oauth_state: OAuthStateCookie = None,
    refresh_token: RefreshCookie = None,
) -> RedirectResponse:
    """Sets only the refresh cookie and redirects to S06; no token ever goes in a URL."""
    try:
        issued = await auth_service.complete_google_login(
            session,
            redis,
            factory,
            code=code,
            state=state,
            state_cookie=oauth_state,
            error=error,
            refresh_cookie=refresh_token,
        )
    except GoogleLoginError:
        failed = RedirectResponse(auth_service.google_done_url(failed=True), status_code=302)
        clear_oauth_state_cookie(failed)
        return failed
    redirect = RedirectResponse(auth_service.google_done_url(), status_code=302)
    redirect.headers["Cache-Control"] = "no-store"
    clear_oauth_state_cookie(redirect)
    if issued.refresh_token is not None:
        set_refresh_cookie(redirect, issued.refresh_token)
    return redirect


@public_router.post(
    "/auth/refresh",
    response_model=AuthSessionResponse,
    dependencies=[Depends(require_same_origin)],
)
async def refresh(
    response: Response,
    session: SessionDep,
    redis: RedisDep,
    refresh_token: RefreshCookie = None,
) -> AuthSessionResponse:
    try:
        issued = await auth_service.refresh(session, redis, refresh_token)
    except AppError as exc:
        if exc.status == 401:
            exc.headers = {**(exc.headers or {}), **clear_refresh_cookie_headers()}
        raise
    return _session_body(issued, response)


@public_router.post(
    "/auth/logout",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(require_same_origin)],
)
async def logout(redis: RedisDep, refresh_token: RefreshCookie = None) -> Response:
    """No Bearer needed (works after the access token expired). Always 204."""
    await auth_service.logout(redis, refresh_token)
    response = Response(status_code=204)
    clear_refresh_cookie(response)
    return response


@public_router.post(
    "/auth/password/forgot",
    status_code=202,
    response_model=AcceptedResponse,
    dependencies=[Depends(ip_rate_limit("password_forgot", auth_service.MAIL_RATE_PER_MIN))],
)
async def forgot_password(
    body: EmailRequest,
    background_tasks: BackgroundTasks,
    redis: RedisDep,
    mailer: MailerDep,
) -> AcceptedResponse:
    await auth_service.enforce_mail_rate_limit(redis, "password_forgot_email", body.email)
    background_tasks.add_task(auth_service.process_password_forgot, body.email, mailer)
    return AcceptedResponse(data=Accepted())


@public_router.post(
    "/auth/password/reset",
    response_model=PasswordResetResponse,
    dependencies=[Depends(ip_rate_limit("password_reset", auth_service.RESET_RATE_PER_MIN))],
)
async def reset_password(
    body: ResetPasswordRequest,
    session: SessionDep,
    redis: RedisDep,
) -> PasswordResetResponse:
    await auth_service.reset_password(session, redis, body.token, body.new_password)
    return PasswordResetResponse(data=PasswordResetResult())


@public_router.post(
    "/auth/guest",
    status_code=201,
    response_model=GuestSessionResponse,
    dependencies=[Depends(ip_rate_limit("guest", lambda s: s.guest_rate_limit_per_min))],
)
async def issue_guest(
    body: GuestRequest, response: Response, redis: RedisDep
) -> GuestSessionResponse:
    response.headers["Cache-Control"] = "no-store"
    guest = await auth_service.issue_guest(redis, body.nickname)
    return GuestSessionResponse(data=guest)


@test_only_router.post(
    "/auth/test-token",
    response_model=TokenBatchResponse,
    dependencies=[Depends(require_internal_token)],
)
async def issue_test_tokens(body: TokenBatchRequest, session: SessionDep) -> TokenBatchResponse:
    """Load-test helper (k6). Registered only when ``ENV=test`` and needs X-Internal-Token."""
    expires_in, tokens = await auth_service.issue_load_test_tokens(
        session,
        count=body.count,
        email_verified=body.email_verified,
        ttl_minutes=body.ttl_minutes,
    )
    return TokenBatchResponse(
        data=TokenBatch(
            expires_in=expires_in,
            tokens=[
                TokenBatchItem(user_id=user_id, access_token=token) for user_id, token in tokens
            ],
        )
    )


def build_router(env: str) -> APIRouter:
    """Public auth routes, plus ``/auth/test-token`` only for ``env == "test"``."""
    built = APIRouter()
    built.include_router(public_router)
    if env == "test":
        built.include_router(test_only_router)
    return built


router = build_router(get_settings().env)

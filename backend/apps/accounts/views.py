from __future__ import annotations

import hmac
from typing import Any

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import serializers as auth_serializers
from apps.accounts import services as auth_services
from apps.accounts.web import (
    OAUTH_STATE_COOKIE,
    REFRESH_COOKIE,
    clear_oauth_state_cookie,
    clear_refresh_cookie,
    reject_disallowed_origin_if_present,
    require_allowed_origin,
    set_oauth_state_cookie,
    set_refresh_cookie,
)
from apps.common.exceptions import ApiError, ErrorCode, Forbidden
from apps.common.ratelimit import attach_rate_limit_header, enforce_ip_rate_limit


def _session_response(
    issued: auth_services.IssuedSession,
    *,
    status_code: int = status.HTTP_200_OK,
) -> Response:
    payload = auth_serializers.AuthSessionSerializer(
        auth_services.serialize_auth_session(issued)
    ).data
    response = Response(payload, status=status_code)
    response["Cache-Control"] = "no-store"
    if issued.refresh_token is not None:
        set_refresh_cookie(response, issued.refresh_token)
    return response


class SignupView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Sign up with email, password, and nickname",
        request=auth_serializers.SignupRequestSerializer,
        responses={201: auth_serializers.AuthSessionSerializer},
    )
    def post(self, request: Request) -> Response:
        reject_disallowed_origin_if_present(request)
        rl = enforce_ip_rate_limit(request, "signup", auth_services.SIGNUP_RATE_PER_MIN)
        serializer = auth_serializers.SignupRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        issued = auth_services.signup(
            email=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
            nickname=serializer.validated_data["nickname"],
            refresh_cookie=request.COOKIES.get(REFRESH_COOKIE),
        )
        return attach_rate_limit_header(
            _session_response(issued, status_code=status.HTTP_201_CREATED),
            rl,
        )


class LoginView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Log in with email and password",
        request=auth_serializers.LoginRequestSerializer,
        responses={200: auth_serializers.AuthSessionSerializer},
    )
    def post(self, request: Request) -> Response:
        reject_disallowed_origin_if_present(request)
        rl = enforce_ip_rate_limit(request, "login", auth_services.LOGIN_RATE_PER_MIN)
        serializer = auth_serializers.LoginRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        issued = auth_services.login(
            email=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
            refresh_cookie=request.COOKIES.get(REFRESH_COOKIE),
        )
        return attach_rate_limit_header(_session_response(issued), rl)


class TokenRefreshView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Refresh access token and rotate refresh session cookie",
        request=None,
        responses={200: auth_serializers.AuthSessionSerializer},
    )
    def post(self, request: Request) -> Response:
        require_allowed_origin(request)
        try:
            issued = auth_services.refresh_session(
                refresh_cookie=request.COOKIES.get(REFRESH_COOKIE),
            )
        except ApiError:
            response = self.handle_exception(
                ApiError(
                    401,
                    ErrorCode.AUTH_REQUIRED,
                    "다시 로그인해 주세요.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
            )
            # A request sent without the cookie has nothing to clear. Its late 401 could otherwise
            # wipe the cookie of a login that completed in the meantime (keepalive refresh).
            if REFRESH_COOKIE in request.COOKIES:
                clear_refresh_cookie(response)
            return response
        return _session_response(issued)


class LogoutView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Log out and revoke refresh session (idempotent)",
        request=None,
        responses={204: None},
    )
    def post(self, request: Request) -> Response:
        require_allowed_origin(request)
        auth_services.logout_session(refresh_cookie=request.COOKIES.get(REFRESH_COOKIE))
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_refresh_cookie(response)
        return response


class VerifyEmailView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Verify email with one-time token",
        request=auth_serializers.VerifyEmailRequestSerializer,
        responses={200: auth_serializers.VerifyEmailResponseSerializer},
    )
    def post(self, request: Request) -> Response:
        serializer = auth_serializers.VerifyEmailRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = auth_services.verify_email(token=serializer.validated_data["token"])
        data = auth_serializers.VerifyEmailResponseSerializer(
            {"user": auth_services.serialize_me(user)}
        ).data
        return Response(data, status=status.HTTP_200_OK)


class VerifyEmailResendView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Resend verification email (always returns 202)",
        request=auth_serializers.EmailRequestSerializer,
        responses={202: auth_serializers.AcceptedResponseSerializer},
    )
    def post(self, request: Request) -> Response:
        rl = enforce_ip_rate_limit(request, "verify_resend", auth_services.MAIL_RATE_PER_MIN)
        serializer = auth_serializers.EmailRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        auth_services.resend_verification_email(email=serializer.validated_data["email"])
        return attach_rate_limit_header(
            Response({"accepted": True}, status=status.HTTP_202_ACCEPTED),
            rl,
        )


class PasswordResetRequestView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Request password reset email (always returns 202)",
        request=auth_serializers.EmailRequestSerializer,
        responses={202: auth_serializers.AcceptedResponseSerializer},
    )
    def post(self, request: Request) -> Response:
        rl = enforce_ip_rate_limit(request, "password_forgot", auth_services.MAIL_RATE_PER_MIN)
        serializer = auth_serializers.EmailRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        auth_services.request_password_reset(email=serializer.validated_data["email"])
        return attach_rate_limit_header(
            Response({"accepted": True}, status=status.HTTP_202_ACCEPTED),
            rl,
        )


class PasswordResetConfirmView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Confirm password reset and revoke all sessions",
        request=auth_serializers.PasswordResetConfirmRequestSerializer,
        responses={200: auth_serializers.PasswordResetResponseSerializer},
    )
    def post(self, request: Request) -> Response:
        rl = enforce_ip_rate_limit(
            request, "password_reset", auth_services.RESET_CONFIRM_RATE_PER_MIN
        )
        serializer = auth_serializers.PasswordResetConfirmRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        auth_services.confirm_password_reset(
            token=serializer.validated_data["token"],
            new_password=serializer.validated_data["new_password"],
        )
        return attach_rate_limit_header(
            Response({"reset": True}, status=status.HTTP_200_OK),
            rl,
        )


class GoogleStartView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "options"]

    @extend_schema(
        summary="Start Google OAuth PKCE flow",
        responses={200: auth_serializers.GoogleStartResponseSerializer},
    )
    def get(self, request: Request) -> Response:
        reject_disallowed_origin_if_present(request)
        rl = enforce_ip_rate_limit(request, "google_start", auth_services.GOOGLE_RATE_PER_MIN)
        authorize_url, state = auth_services.start_google_login()
        response = Response({"authorize_url": authorize_url}, status=status.HTTP_200_OK)
        response["Cache-Control"] = "no-store"
        set_oauth_state_cookie(response, state)
        return attach_rate_limit_header(response, rl)


class GoogleExchangeView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Complete Google OAuth PKCE exchange",
        request=auth_serializers.GoogleExchangeRequestSerializer,
        responses={
            200: auth_serializers.AuthSessionSerializer,
            201: auth_serializers.AuthSessionSerializer,
        },
    )
    def post(self, request: Request) -> Response:
        reject_disallowed_origin_if_present(request)
        rl = enforce_ip_rate_limit(request, "google_callback", auth_services.GOOGLE_RATE_PER_MIN)
        serializer = auth_serializers.GoogleExchangeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            issued, created = auth_services.complete_google_login(
                code=serializer.validated_data["code"],
                state=serializer.validated_data["state"],
                state_cookie=request.COOKIES.get(OAUTH_STATE_COOKIE),
                refresh_cookie=request.COOKIES.get(REFRESH_COOKIE),
            )
        except ApiError as exc:
            response = self.handle_exception(exc)
            clear_oauth_state_cookie(response)
            return response

        status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        response = _session_response(issued, status_code=status_code)
        clear_oauth_state_cookie(response)
        return attach_rate_limit_header(response, rl)


class GuestView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Issue a 3-hour guest token for Golden Bell",
        request=auth_serializers.GuestRequestSerializer,
        responses={201: auth_serializers.GuestSessionSerializer},
    )
    def post(self, request: Request) -> Response:
        rl = enforce_ip_rate_limit(
            request,
            "guest",
            int(getattr(settings, "GUEST_RATE_LIMIT_PER_MIN", 60)),
        )
        serializer = auth_serializers.GuestRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        guest = auth_services.issue_guest_session(
            nickname=serializer.validated_data["nickname"],
        )
        data = auth_serializers.GuestSessionSerializer(guest).data
        response = Response(data, status=status.HTTP_201_CREATED)
        response["Cache-Control"] = "no-store"
        return attach_rate_limit_header(response, rl)


class TestTokenView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Mint load-test access tokens (non-prod only)",
        request=auth_serializers.TestTokenRequestSerializer,
        responses={200: auth_serializers.TestTokenResponseSerializer},
    )
    def post(self, request: Request) -> Response:
        expected = getattr(settings, "INTERNAL_TOKEN", "")
        provided = request.META.get("HTTP_X_INTERNAL_TOKEN", "")
        if (
            not expected
            or not isinstance(provided, str)
            or not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))
        ):
            raise Forbidden(code=ErrorCode.FORBIDDEN, message="접근 권한이 없어요.")

        serializer = auth_serializers.TestTokenRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        expires_in, tokens = auth_services.issue_test_tokens(
            count=serializer.validated_data["count"],
            email_verified=serializer.validated_data["email_verified"],
            ttl_minutes=serializer.validated_data["ttl_minutes"],
        )
        response = Response({"expires_in": expires_in, "tokens": tokens}, status=status.HTTP_200_OK)
        response["Cache-Control"] = "no-store"
        return response


class MeView(APIView):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "patch", "delete", "options"]

    @extend_schema(
        summary="Get authenticated user profile",
        responses={200: auth_serializers.MeSerializer},
    )
    def get(self, request: Request) -> Response:
        data = auth_serializers.MeSerializer(auth_services.serialize_me(request.user)).data
        return Response(data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Update authenticated user nickname",
        request=auth_serializers.UpdateMeRequestSerializer,
        responses={200: auth_serializers.MeSerializer},
    )
    def patch(self, request: Request) -> Response:
        serializer = auth_serializers.UpdateMeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = auth_services.update_me_nickname(
            user=request.user,
            nickname=serializer.validated_data["nickname"],
        )
        data = auth_serializers.MeSerializer(auth_services.serialize_me(user)).data
        return Response(data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Soft-delete authenticated user and revoke all sessions",
        responses={204: None},
    )
    def delete(self, request: Request) -> Response:
        auth_services.delete_me(user=request.user)
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_refresh_cookie(response)
        return response

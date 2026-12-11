from django.conf import settings
from django.urls import path

from apps.accounts.views import (
    GoogleExchangeView,
    GoogleStartView,
    GuestView,
    LoginView,
    LogoutView,
    MeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    SignupView,
    TestTokenView,
    TokenRefreshView,
    VerifyEmailResendView,
    VerifyEmailView,
)

app_name = "accounts"

urlpatterns = [
    path("auth/signup", SignupView.as_view(), name="auth-signup"),
    path("auth/login", LoginView.as_view(), name="auth-login"),
    path("auth/logout", LogoutView.as_view(), name="auth-logout"),
    path("auth/token/refresh", TokenRefreshView.as_view(), name="auth-token-refresh"),
    path("auth/verify-email", VerifyEmailView.as_view(), name="auth-verify-email"),
    path(
        "auth/verify-email/resend",
        VerifyEmailResendView.as_view(),
        name="auth-verify-email-resend",
    ),
    path("auth/password/reset", PasswordResetRequestView.as_view(), name="auth-password-reset"),
    path(
        "auth/password/reset/confirm",
        PasswordResetConfirmView.as_view(),
        name="auth-password-reset-confirm",
    ),
    path("auth/google/start", GoogleStartView.as_view(), name="auth-google-start"),
    path("auth/google", GoogleExchangeView.as_view(), name="auth-google"),
    path("auth/guest", GuestView.as_view(), name="auth-guest"),
    path("me", MeView.as_view(), name="me"),
]

if getattr(settings, "AUTH_TEST_TOKEN_ENABLED", False) and not getattr(
    settings, "IS_PRODUCTION", False
):
    urlpatterns.append(path("auth/test-token", TestTokenView.as_view(), name="auth-test-token"))

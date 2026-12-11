from __future__ import annotations

from rest_framework.authentication import BaseAuthentication
from rest_framework.request import Request


class PlaceholderBearerAuthentication(BaseAuthentication):
    """Placeholder authenticator until F-AUTH installs JWT authentication.

    Always returns None (unauthenticated) while advertising 'Bearer' so DRF
    responds with 401 AUTH_REQUIRED + WWW-Authenticate: Bearer on protected
    views instead of 403 FORBIDDEN, keeping Session and Basic auth disabled.
    """

    def authenticate(self, request: Request) -> None:
        return None

    def authenticate_header(self, request: Request) -> str:
        return "Bearer"

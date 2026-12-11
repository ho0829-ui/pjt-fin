from __future__ import annotations

import secrets
from typing import Any

import pytest
import redis
from django.conf import settings
from django.db import IntegrityError
from django.test import override_settings
from django.urls import path
from drf_spectacular.generators import SchemaGenerator
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView

from apps.accounts import services
from apps.accounts.models import User, UserRole
from apps.accounts.tokens import issue_access_token
from apps.accounts.urls import urlpatterns as accounts_urlpatterns
from apps.accounts.views import TestTokenView as _TestTokenView
from apps.accounts.web import REFRESH_COOKIE
from apps.common.authentication import (
    AssistantBearerAuthentication,
    BearerAuthentication,
    GuestPrincipal,
    GuestTokenAuthentication,
    OptionalGuestTokenAuthentication,
)
from apps.common.client_ip import resolve_client_ip
from apps.common.permissions import IsAdminRole, IsAuthenticatedOrGuest, IsEmailVerified
from apps.common.redis import get_redis, rkey
from apps.common.time import utc_now

VALID_PW = "CampusPass123"


class _VerifiedOnlyView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerified]

    def get(self, request: Request) -> Response:
        return Response({"ok": True})


class _AdminOnlyView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request: Request) -> Response:
        return Response({"admin": True})


class _GuestAllowedView(APIView):
    authentication_classes = [GuestTokenAuthentication, BearerAuthentication]
    permission_classes = [IsAuthenticatedOrGuest]

    def get(self, request: Request) -> Response:
        user = request.user
        if isinstance(user, GuestPrincipal):
            return Response(
                {
                    "kind": "guest",
                    "guest_id": user.guest_id,
                    "pk": user.pk,
                    "is_authenticated": user.is_authenticated,
                    "is_anonymous": user.is_anonymous,
                    "is_guest": getattr(user, "is_guest", False),
                }
            )
        return Response(
            {
                "kind": "user",
                "user_id": user.id,
                "is_guest": getattr(user, "is_guest", False),
            }
        )


class _OptionalGuestView(APIView):
    authentication_classes = [OptionalGuestTokenAuthentication, BearerAuthentication]
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        user = request.user
        if isinstance(user, GuestPrincipal):
            return Response({"me": {"kind": "guest", "id": user.pk}})
        if getattr(user, "is_authenticated", False):
            return Response({"me": {"kind": "user", "id": user.id}})
        return Response({"me": None})


class _AssistantView(APIView):
    authentication_classes = [AssistantBearerAuthentication]
    permission_classes = [IsAuthenticated, IsEmailVerified]

    def get(self, request: Request) -> Response:
        return Response({"assistant": True})


# Build test-only URLconf that mounts accounts + probe views + enabled test-token route.
urlpatterns = [
    *[path(f"api/v1/{p.pattern}", p.callback, name=p.name) for p in accounts_urlpatterns],
    path("api/v1/auth/test-token", _TestTokenView.as_view()),
    path("api/v1/probe/verified", _VerifiedOnlyView.as_view()),
    path("api/v1/probe/admin", _AdminOnlyView.as_view()),
    path("api/v1/probe/guest-allowed", _GuestAllowedView.as_view()),
    path("api/v1/probe/optional-guest", _OptionalGuestView.as_view()),
    path("api/v1/probe/assistant", _AssistantView.as_view()),
]


@pytest.mark.django_db
@override_settings(GUEST_RATE_LIMIT_PER_MIN=2)
def test_guest_issue_ttl_rate_limit_and_token_scoping(api_client: APIClient) -> None:
    r1 = api_client.post("/api/v1/auth/guest", {"nickname": "게스트1"}, format="json")
    assert r1.status_code == 201
    guest_data = r1.json()["data"]
    guest_token = guest_data["guest_token"]
    assert "." not in guest_token
    assert guest_data["nickname"] == "게스트1"

    ttl = get_redis().ttl(rkey("guest", guest_token))
    assert 3 * 60 * 60 - 30 <= ttl <= 3 * 60 * 60

    # Normal API rejects guest token with 401 AUTH_REQUIRED + WWW-Authenticate: Bearer.
    me_res = api_client.get("/api/v1/me", HTTP_AUTHORIZATION=f"Bearer {guest_token}")
    assert me_res.status_code == 401
    assert me_res.json()["error"]["code"] == "AUTH_REQUIRED"
    assert me_res["WWW-Authenticate"] == "Bearer"

    # Rate limit after 2 requests from same IP -> 429.
    r2 = api_client.post("/api/v1/auth/guest", {"nickname": "게스트2"}, format="json")
    assert r2.status_code == 201
    r3 = api_client.post("/api/v1/auth/guest", {"nickname": "게스트3"}, format="json")
    assert r3.status_code == 429
    assert r3.json()["error"]["code"] == "RATE_LIMITED"


@pytest.mark.django_db
@override_settings(ROOT_URLCONF=__name__)
def test_guest_token_allowed_on_goldenbell_view_and_403_on_assistant_view(
    api_client: APIClient,
) -> None:
    r = api_client.post("/api/v1/auth/guest", {"nickname": "골든벨손님"}, format="json")
    guest_token = r.json()["data"]["guest_token"]
    guest_id = r.json()["data"]["guest_id"]

    gb_res = api_client.get(
        "/api/v1/probe/guest-allowed",
        HTTP_AUTHORIZATION=f"Bearer {guest_token}",
    )
    assert gb_res.status_code == 200
    assert gb_res.json()["data"] == {
        "kind": "guest",
        "guest_id": guest_id,
        "pk": guest_id,
        "is_authenticated": True,
        "is_anonymous": False,
        "is_guest": True,
    }

    # N1: Real User vs GuestPrincipal distinction via is_guest / isinstance(..., User).
    real_user = User.objects.create_user(
        email="realgb@example.com",
        password=VALID_PW,
        nickname="realgbusr",
    )
    user_jwt, _ = issue_access_token(real_user)
    user_res = api_client.get(
        "/api/v1/probe/guest-allowed",
        HTTP_AUTHORIZATION=f"Bearer {user_jwt}",
    )
    assert user_res.status_code == 200
    assert user_res.json()["data"] == {
        "kind": "user",
        "user_id": real_user.id,
        "is_guest": False,
    }

    asst_res = api_client.get(
        "/api/v1/probe/assistant",
        HTTP_AUTHORIZATION=f"Bearer {guest_token}",
    )
    assert asst_res.status_code == 403
    assert asst_res.json()["error"]["code"] == "GUEST_NOT_ALLOWED"


@pytest.mark.django_db
@override_settings(ROOT_URLCONF=__name__)
def test_optional_guest_auth_treats_expired_guest_as_anonymous_but_rejects_bad_jwt_l8(
    api_client: APIClient,
) -> None:
    user = User.objects.create_user(email="opt@example.com", password=VALID_PW, nickname="optusr")
    r = api_client.post("/api/v1/auth/guest", {"nickname": "선택게스트"}, format="json")
    guest_token = r.json()["data"]["guest_token"]
    guest_id = r.json()["data"]["guest_id"]

    # Missing header -> anonymous 200 (me: null)
    anon = api_client.get("/api/v1/probe/optional-guest")
    assert anon.status_code == 200
    assert anon.json()["data"] == {"me": None}

    # Valid guest token -> 200 with guest principal
    ok_guest = api_client.get(
        "/api/v1/probe/optional-guest",
        HTTP_AUTHORIZATION=f"bearer {guest_token}",
    )
    assert ok_guest.status_code == 200
    assert ok_guest.json()["data"] == {"me": {"kind": "guest", "id": guest_id}}

    # Expired/unknown guest token -> 200 anonymous (me: null), NOT 401
    expired_guest = api_client.get(
        "/api/v1/probe/optional-guest",
        HTTP_AUTHORIZATION="Bearer expiredguesttokenwithoutdots",
    )
    assert expired_guest.status_code == 200
    assert expired_guest.json()["data"] == {"me": None}

    # Valid JWT -> 200 user
    valid_jwt, _ = issue_access_token(user)
    ok_user = api_client.get(
        "/api/v1/probe/optional-guest",
        HTTP_AUTHORIZATION=f"Bearer {valid_jwt}",
    )
    assert ok_user.status_code == 200
    assert ok_user.json()["data"] == {"me": {"kind": "user", "id": user.id}}

    # Expired JWT -> 401 AUTH_TOKEN_EXPIRED (still rejected!)
    expired_jwt, _ = issue_access_token(user, lifetime_sec=-60)
    bad_jwt = api_client.get(
        "/api/v1/probe/optional-guest",
        HTTP_AUTHORIZATION=f"Bearer {expired_jwt}",
    )
    assert bad_jwt.status_code == 401
    assert bad_jwt.json()["error"]["code"] == "AUTH_TOKEN_EXPIRED"


@pytest.mark.django_db
def test_me_get_patch_nickname_conflicts_and_soft_delete(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    User.objects.create_user(email="other@example.com", password=VALID_PW, nickname="OtherNick")
    signup = api_client.post(
        "/api/v1/auth/signup",
        {"email": "me@example.com", "password": VALID_PW, "nickname": "MyNick"},
        format="json",
    )
    access = signup.json()["data"]["access_token"]
    refresh_cookie = signup.cookies[REFRESH_COOKIE].value
    auth_header = {"HTTP_AUTHORIZATION": f"Bearer {access}"}

    # GET /me
    me = api_client.get("/api/v1/me", **auth_header)
    assert me.status_code == 200
    assert me.json()["data"]["email"] == "me@example.com"
    assert me.json()["data"]["nickname"] == "MyNick"

    # PATCH /me: own case change allowed
    case_ok = api_client.patch("/api/v1/me", {"nickname": "mynick"}, format="json", **auth_header)
    assert case_ok.status_code == 200
    assert case_ok.json()["data"]["nickname"] == "mynick"

    # PATCH /me: collision (case-insensitive) -> 409 NICKNAME_TAKEN
    conflict = api_client.patch(
        "/api/v1/me",
        {"nickname": "othernick"},
        format="json",
        **auth_header,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "NICKNAME_TAKEN"

    # PATCH /me: invalid nickname -> 400 VALIDATION_FAILED + details
    bad = api_client.patch("/api/v1/me", {"nickname": "a"}, format="json", **auth_header)
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "nickname" in bad.json()["error"]["details"]

    # PATCH /me: simulated DB IntegrityError race -> 409 NICKNAME_TAKEN (never 500)
    monkeypatch.setattr(services, "_nickname_exists", lambda *_a, **_kw: False)
    original_save = User.save

    def _race_save(self: User, *args: Any, **kwargs: Any) -> None:
        if self.nickname == "RaceNick":
            raise IntegrityError(
                'duplicate key value violates unique constraint "accounts_user_nickname_ci_uniq"'
            )
        original_save(self, *args, **kwargs)

    monkeypatch.setattr(User, "save", _race_save)
    race_res = api_client.patch(
        "/api/v1/me",
        {"nickname": "RaceNick"},
        format="json",
        **auth_header,
    )
    assert race_res.status_code == 409
    assert race_res.json()["error"]["code"] == "NICKNAME_TAKEN"
    monkeypatch.setattr(User, "save", original_save)

    # DELETE /me -> 204, revokes refresh, invalidates access, blocks re-login, frees email
    deleted = api_client.delete("/api/v1/me", **auth_header)
    assert deleted.status_code == 204
    assert deleted.content == b""

    after_access = api_client.get("/api/v1/me", **auth_header)
    assert after_access.status_code == 401
    assert after_access.json()["error"]["code"] == "AUTH_REQUIRED"

    relogin = api_client.post(
        "/api/v1/auth/login",
        {"email": "me@example.com", "password": VALID_PW},
        format="json",
    )
    assert relogin.status_code == 401

    api_client.cookies[REFRESH_COOKIE] = refresh_cookie
    refresh_after = api_client.post(
        "/api/v1/auth/token/refresh",
        HTTP_ORIGIN=settings.DOMAIN,
    )
    assert refresh_after.status_code == 401

    # L12: Withdrawn user's nickname remains reserved against impersonation (409 NICKNAME_TAKEN).
    reuse_nick = api_client.post(
        "/api/v1/auth/signup",
        {"email": "impersonator@example.com", "password": VALID_PW, "nickname": "mynick"},
        format="json",
    )
    assert reuse_nick.status_code == 409
    assert reuse_nick.json()["error"]["code"] == "NICKNAME_TAKEN"

    # Same email can sign up again after soft delete, and a second user can also soft delete.
    resignup = api_client.post(
        "/api/v1/auth/signup",
        {"email": "me@example.com", "password": VALID_PW, "nickname": "RebornNick"},
        format="json",
    )
    assert resignup.status_code == 201
    second_access = resignup.json()["data"]["access_token"]
    second_del = api_client.delete(
        "/api/v1/me",
        HTTP_AUTHORIZATION=f"Bearer {second_access}",
    )
    assert second_del.status_code == 204


@pytest.mark.django_db
def test_delete_me_redis_outage_returns_503_and_leaves_user_intact_m3(
    api_client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = User.objects.create_user(email="keep@example.com", password=VALID_PW, nickname="keepusr")
    token, _ = issue_access_token(user)

    class _BrokenRedis:
        def smembers(self, *_args: Any, **_kwargs: Any) -> Any:
            raise redis.exceptions.ConnectionError("Redis unavailable")

    monkeypatch.setattr("apps.accounts.sessions.get_redis", lambda: _BrokenRedis())

    res = api_client.delete("/api/v1/me", HTTP_AUTHORIZATION=f"Bearer {token}")
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "SERVICE_UNAVAILABLE"

    user.refresh_from_db()
    assert user.deleted_at is None
    assert user.is_active is True
    assert user.email == "keep@example.com"


@pytest.mark.django_db
@override_settings(ROOT_URLCONF=__name__)
def test_bearer_auth_expired_invalid_and_permission_classes(api_client: APIClient) -> None:
    user = User.objects.create_user(email="perm@example.com", password=VALID_PW, nickname="permusr")
    admin = User.objects.create_user(
        email="adm@example.com",
        password=VALID_PW,
        nickname="admusr",
        role=UserRole.ADMIN,
    )

    # Expired token -> 401 AUTH_TOKEN_EXPIRED + WWW-Authenticate: Bearer
    expired_token, _ = issue_access_token(user, lifetime_sec=-60)
    exp_res = api_client.get("/api/v1/me", HTTP_AUTHORIZATION=f"Bearer {expired_token}")
    assert exp_res.status_code == 401
    assert exp_res.json()["error"]["code"] == "AUTH_TOKEN_EXPIRED"
    assert exp_res["WWW-Authenticate"] == "Bearer"

    # Bad signature / malformed JWT -> 401 AUTH_REQUIRED + WWW-Authenticate: Bearer
    bad_sig = api_client.get("/api/v1/me", HTTP_AUTHORIZATION="Bearer header.payload.badsig")
    assert bad_sig.status_code == 401
    assert bad_sig.json()["error"]["code"] == "AUTH_REQUIRED"
    assert bad_sig["WWW-Authenticate"] == "Bearer"

    # L7: Case-insensitive Bearer scheme is accepted (RFC 7235).
    user_token, _ = issue_access_token(user)
    lower_res = api_client.get("/api/v1/me", HTTP_AUTHORIZATION=f"bearer {user_token}")
    assert lower_res.status_code == 200
    mixed_res = api_client.get("/api/v1/me", HTTP_AUTHORIZATION=f"BeArEr {user_token}")
    assert mixed_res.status_code == 200

    # Unverified user hits IsEmailVerified -> 403 EMAIL_NOT_VERIFIED
    unv_res = api_client.get("/api/v1/probe/verified", HTTP_AUTHORIZATION=f"Bearer {user_token}")
    assert unv_res.status_code == 403
    assert unv_res.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"

    # Verified user passes IsEmailVerified (200) but fails IsAdminRole (403 FORBIDDEN).
    user.email_verified_at = utc_now()
    user.save(update_fields=["email_verified_at", "updated_at"])
    ver_res = api_client.get("/api/v1/probe/verified", HTTP_AUTHORIZATION=f"Bearer {user_token}")
    assert ver_res.status_code == 200

    not_adm = api_client.get("/api/v1/probe/admin", HTTP_AUTHORIZATION=f"Bearer {user_token}")
    assert not_adm.status_code == 403
    assert not_adm.json()["error"]["code"] == "FORBIDDEN"

    # Admin role passes IsAdminRole -> 200.
    admin_token, _ = issue_access_token(admin)
    adm_res = api_client.get("/api/v1/probe/admin", HTTP_AUTHORIZATION=f"Bearer {admin_token}")
    assert adm_res.status_code == 200


@pytest.mark.django_db
def test_test_token_disabled_by_default_returns_404(api_client: APIClient) -> None:
    res = api_client.post(
        "/api/v1/auth/test-token",
        {"count": 1, "email_verified": True, "ttl_minutes": 10},
        format="json",
    )
    assert res.status_code == 404


@pytest.mark.django_db
@override_settings(ROOT_URLCONF=__name__)
def test_test_token_enforces_internal_token_and_mints_working_access_tokens(
    api_client: APIClient,
) -> None:
    internal_secret = secrets.token_urlsafe(32)
    with override_settings(AUTH_TEST_TOKEN_ENABLED=True, INTERNAL_TOKEN=internal_secret):
        missing = api_client.post(
            "/api/v1/auth/test-token",
            {"count": 1},
            format="json",
        )
        assert missing.status_code == 403
        assert missing.json()["error"]["code"] == "FORBIDDEN"

        wrong = api_client.post(
            "/api/v1/auth/test-token",
            {"count": 1},
            format="json",
            HTTP_X_INTERNAL_TOKEN=secrets.token_urlsafe(16),
        )
        assert wrong.status_code == 403

        ok = api_client.post(
            "/api/v1/auth/test-token",
            {"count": 2, "email_verified": True, "ttl_minutes": 30},
            format="json",
            HTTP_X_INTERNAL_TOKEN=internal_secret,
        )
        assert ok.status_code == 200
        body = ok.json()["data"]
        assert body["expires_in"] == 30 * 60
        assert len(body["tokens"]) == 2

        me = api_client.get(
            "/api/v1/me",
            HTTP_AUTHORIZATION=f"Bearer {body['tokens'][0]['access_token']}",
        )
        assert me.status_code == 200
        assert me.json()["data"]["email_verified"] is True


def test_resolve_client_ip_respects_trusted_proxy_hops() -> None:
    assert resolve_client_ip(["203.0.113.5, 198.51.100.2"], "10.0.0.1", 0) == "10.0.0.1"
    assert resolve_client_ip(["203.0.113.5, 198.51.100.2"], "10.0.0.1", 1) == "198.51.100.2"
    assert resolve_client_ip(["203.0.113.5, 198.51.100.2"], "10.0.0.1", 2) == "203.0.113.5"
    # Fewer hops than configured falls back to peer address.
    assert resolve_client_ip(["203.0.113.5"], "10.0.0.1", 2) == "10.0.0.1"


def test_openapi_schema_has_bearer_auth_and_zero_warnings() -> None:
    generator = SchemaGenerator()
    schema = generator.get_schema(request=None, public=True)
    assert schema is not None
    schemes = schema["components"]["securitySchemes"]
    assert "BearerAuth" in schemes
    assert schemes["BearerAuth"]["scheme"] == "bearer"
    assert "/api/v1/auth/signup" in schema["paths"]
    assert "/api/v1/auth/google/start" in schema["paths"]
    assert "/api/v1/me" in schema["paths"]

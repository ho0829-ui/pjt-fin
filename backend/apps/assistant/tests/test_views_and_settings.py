from __future__ import annotations

import importlib
import secrets
import sys
from unittest.mock import patch

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.accounts.tokens import issue_access_token
from apps.assistant import guards
from apps.common.exceptions import ErrorCode, ServiceUnavailable
from apps.common.redis import get_redis
from apps.common.time import utc_now


def _create_user(
    *,
    email: str,
    nickname: str,
    role: str = UserRole.USER,
    verified: bool = True,
) -> tuple[User, str]:
    user = User.objects.create_user(
        email=email,
        password=f"CampusPass_{secrets.token_hex(4)}",
        nickname=nickname,
        role=role,
        email_verified_at=utc_now() if verified else None,
    )
    token, _ = issue_access_token(user)
    return user, token


def _issue_guest_token(api_client: APIClient) -> str:
    res = api_client.post("/api/v1/auth/guest", data={"nickname": "게스트A"}, format="json")
    assert res.status_code == 201
    return res.json()["data"]["guest_token"]


@pytest.mark.django_db
def test_me_ai_usage_normal_verified_and_unverified(api_client: APIClient) -> None:
    user, token = _create_user(email="ai-user@example.com", nickname="aiuser1", verified=True)
    guards.take_daily_question(user.id, limit=30)
    guards.take_daily_question(user.id, limit=30)

    with override_settings(
        AI_USER_DAILY_LIMIT=30,
        LLM_MODE="mock",
        LLM_MOCK_SCENARIO="ok",
        AI_DAILY_BUDGET_TOKENS=None,
    ):
        res = api_client.get(
            "/api/v1/me/ai-usage",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
    assert res.status_code == 200
    body = res.json()
    assert body["meta"] == {}
    assert body["data"] == {
        "used_today": 2,
        "daily_limit": 30,
        "remaining": 28,
        "unlimited": False,
        "ai_mode": "mock",
        "budget_exceeded": False,
    }

    # Unverified logged-in users can also view their usage status (04-api.md §1).
    _unverified, unverified_token = _create_user(
        email="ai-unverified@example.com",
        nickname="aiunver1",
        verified=False,
    )
    res_unverified = api_client.get(
        "/api/v1/me/ai-usage",
        HTTP_AUTHORIZATION=f"Bearer {unverified_token}",
    )
    assert res_unverified.status_code == 200
    assert res_unverified.json()["data"]["used_today"] == 0


@pytest.mark.django_db
def test_me_ai_usage_rejects_anonymous_401_and_guest_403(api_client: APIClient) -> None:
    anon_res = api_client.get("/api/v1/me/ai-usage")
    assert anon_res.status_code == 401
    assert anon_res["WWW-Authenticate"] == "Bearer"
    assert anon_res.json()["error"]["code"] == ErrorCode.AUTH_REQUIRED.value

    guest_token = _issue_guest_token(api_client)
    guest_res = api_client.get(
        "/api/v1/me/ai-usage",
        HTTP_AUTHORIZATION=f"Bearer {guest_token}",
    )
    assert guest_res.status_code == 403
    assert guest_res.json()["error"]["code"] == ErrorCode.GUEST_NOT_ALLOWED.value


@pytest.mark.django_db
def test_me_ai_usage_zero_limit_budget_exceeded_and_live_mode(api_client: APIClient) -> None:
    _user, token = _create_user(email="ai-limit@example.com", nickname="ailimit1")
    get_redis().set(guards.ai_budget_key(), "5000", ex=60)

    with override_settings(
        AI_USER_DAILY_LIMIT=0,
        LLM_MODE="live",
        LLM_MOCK_SCENARIO="ok",
        AI_DAILY_BUDGET_TOKENS=5000,
    ):
        res = api_client.get(
            "/api/v1/me/ai-usage",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )

    assert res.status_code == 200
    assert res.json()["data"] == {
        "used_today": 0,
        "daily_limit": 0,
        "remaining": 0,
        "unlimited": False,
        "ai_mode": "live",
        "budget_exceeded": True,
    }


@pytest.mark.django_db
def test_admin_ai_check_permissions_and_proxy_forwarding(api_client: APIClient) -> None:
    # Anonymous -> 401
    anon_res = api_client.get("/api/v1/admin/ai/check")
    assert anon_res.status_code == 401
    assert anon_res.json()["error"]["code"] == ErrorCode.AUTH_REQUIRED.value

    # Regular user -> 403 FORBIDDEN
    _user, user_token = _create_user(email="normal-ai@example.com", nickname="normalai1")
    user_res = api_client.get(
        "/api/v1/admin/ai/check",
        HTTP_AUTHORIZATION=f"Bearer {user_token}",
    )
    assert user_res.status_code == 403
    assert user_res.json()["error"]["code"] == ErrorCode.FORBIDDEN.value

    # Admin -> 200 with proxy payload wrapped in standard {data, meta}
    _admin, admin_token = _create_user(
        email="admin-ai@example.com",
        nickname="adminai1",
        role=UserRole.ADMIN,
    )
    fake_payload = {
        "ok": True,
        "ai_mode": "mock",
        "checked_at": "2026-12-12T00:00:00Z",
        "checks": [
            {
                "name": "config",
                "ok": True,
                "latency_ms": 0,
                "detail": "목업 모드",
                "skipped": True,
                "expected_dimensions": None,
                "actual_dimensions": None,
            }
        ],
    }
    with patch("apps.assistant.proxy.llm_check", return_value=fake_payload) as mock_check:
        admin_res = api_client.get(
            "/api/v1/admin/ai/check",
            HTTP_AUTHORIZATION=f"Bearer {admin_token}",
        )
    assert admin_res.status_code == 200
    assert mock_check.call_count == 1
    assert admin_res.json() == {"data": fake_payload, "meta": {}}

    # Proxy unreachable -> 503 AI_UNAVAILABLE
    with patch(
        "apps.assistant.proxy.llm_check",
        side_effect=ServiceUnavailable(
            code=ErrorCode.AI_UNAVAILABLE,
            message="AI 서비스에 연결할 수 없어요.",
            details={"reason": "upstream_error"},
        ),
    ):
        down_res = api_client.get(
            "/api/v1/admin/ai/check",
            HTTP_AUTHORIZATION=f"Bearer {admin_token}",
        )
    assert down_res.status_code == 503
    assert down_res.json()["error"]["code"] == ErrorCode.AI_UNAVAILABLE.value
    assert down_res.json()["error"]["details"] == {"reason": "upstream_error"}


def _reload_prod() -> object:
    sys.modules.pop("config.settings.prod", None)
    try:
        return importlib.import_module("config.settings.prod")
    finally:
        sys.modules.pop("config.settings.prod", None)


def test_prod_settings_requires_internal_token_when_llm_mode_is_live(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DJANGO_SECRET_KEY", secrets.token_urlsafe(50))
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "2")
    monkeypatch.setenv("DATABASE_URL", "postgres://app:app@localhost:5432/campus_v2")
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "api.campus.example")
    monkeypatch.setenv("DOMAIN", "https://campus.example")
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "")
    monkeypatch.setenv("AUTH_TEST_TOKEN_ENABLED", "0")
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("INTERNAL_API_TOKEN", "")

    with pytest.raises(ImproperlyConfigured, match="INTERNAL_API_TOKEN"):
        _reload_prod()

    monkeypatch.setenv("INTERNAL_API_TOKEN", secrets.token_urlsafe(24))
    mod = _reload_prod()
    assert mod.LLM_MODE == "live"
    assert mod.INTERNAL_API_TOKEN != ""


def test_admin_ai_check_serializer_documents_reasoning_tokens_and_reason() -> None:
    from apps.assistant.serializers import AdminAiCheckSerializer

    payload = {
        "ok": False,
        "ai_mode": "live",
        "checked_at": "2026-12-13T00:00:00Z",
        "checks": [
            {
                "name": "chat",
                "ok": True,
                "latency_ms": 900,
                "detail": "단건 채팅 응답 성공, reasoning_tokens=64",
                "skipped": False,
                "reasoning_tokens": 64,
                "reason": None,
            },
            {
                "name": "embedding",
                "ok": False,
                "latency_ms": 300,
                "detail": "AI 모델 설정을 확인해야 해요. (reason=model_not_found)",
                "expected_dimensions": 1536,
                "reason": "model_not_found",
            },
        ],
    }
    serializer = AdminAiCheckSerializer(data=payload)
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data["checks"][0]["reasoning_tokens"] == 64
    assert serializer.validated_data["checks"][1]["reason"] == "model_not_found"

    bad = AdminAiCheckSerializer(
        data={**payload, "checks": [{**payload["checks"][0], "reason": "raw upstream text"}]}
    )
    assert not bad.is_valid()

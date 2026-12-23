"""Admins are not refused by the daily AI limits, but everything they use is still counted."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import AnonymousUser
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.assistant import chat, guards, proxy
from apps.assistant.tests.test_ta_chat import _create_user, _det_vector, _parse_sse, _read_stream
from apps.common.exceptions import ErrorCode
from apps.common.redis import get_redis
from apps.common.time import utc_now

LIMIT = 30


class _FullBudgetProxy:
    """ai-proxy whose daily budget is used up: 429 unless the internal request is exempt."""

    def __init__(self) -> None:
        self.bodies: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append((request.url.path, body))
        if body.get("budget_exempt") is not True:
            return httpx.Response(
                429,
                json={"error": {"code": "AI_BUDGET_EXCEEDED", "message": "초과", "details": {}}},
            )
        if request.url.path == "/internal/embed":
            vectors = [_det_vector(text) for text in body["texts"]]
            return httpx.Response(
                200, json={"vectors": vectors, "model": "mock", "dim": 1536, "tokens": 5}
            )
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text=(
                'event: meta\ndata: {"model": "mock"}\n\n'
                'event: token\ndata: {"text": "답이에요."}\n\n'
                'event: done\ndata: {"tokens_in": 12, "tokens_out": 3}\n\n'
            ),
        )


@contextmanager
def _full_budget_proxy() -> Iterator[_FullBudgetProxy]:
    upstream = _FullBudgetProxy()
    transport = httpx.MockTransport(upstream)
    sync_client, async_client = httpx.Client, httpx.AsyncClient
    with (
        override_settings(
            LLM_MODE="mock",
            LLM_MOCK_SCENARIO="ok",
            AI_USER_RPM=0,
            AI_USER_DAILY_LIMIT=LIMIT,
        ),
        patch.object(
            proxy.httpx, "Client", lambda **kw: sync_client(**{**kw, "transport": transport})
        ),
        patch.object(
            proxy.httpx, "AsyncClient", lambda **kw: async_client(**{**kw, "transport": transport})
        ),
    ):
        yield upstream


def _ask(api_client: APIClient, token: str, **extra: Any) -> list[tuple[str, Any]]:
    res = api_client.post(
        "/api/v1/ta/chat",
        data={"message": "교착 상태가 뭐예요?", "hint_level": 1, **extra},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {token}",
    )
    assert res.status_code == 200
    return _read_stream(res)


def _admin(name: str) -> tuple[User, str]:
    return _create_user(email=f"{name}@example.com", nickname=name, role=UserRole.ADMIN)


def _use_all_questions(user: User) -> None:
    get_redis().set(guards.ai_usage_key(user.id), str(LIMIT), ex=60)


@pytest.mark.django_db
def test_only_an_active_admin_role_is_unlimited() -> None:
    admin, _ = _admin("unladmin1")
    user, _ = _create_user(email="unluser1@example.com", nickname="unluser1")
    assert guards.has_unlimited_ai(admin) is True
    assert guards.has_unlimited_ai(user) is False

    user.is_staff = True
    user.is_superuser = True
    assert guards.has_unlimited_ai(user) is False

    admin.is_active = False
    assert guards.has_unlimited_ai(admin) is False
    admin.is_active = True
    admin.deleted_at = utc_now()
    assert guards.has_unlimited_ai(admin) is False

    assert guards.has_unlimited_ai(AnonymousUser()) is False
    assert guards.has_unlimited_ai(None) is False


def test_unlimited_question_is_counted_and_refunded() -> None:
    day = guards.take_daily_question(901, limit=1, unlimited=True)
    assert day is not None
    assert guards.take_daily_question(901, limit=1, unlimited=True) == day
    assert guards.used_today(901) == 2
    assert 0 < get_redis().ttl(guards.ai_usage_key(901)) <= guards.AI_USAGE_TTL_SEC

    guards.refund_daily_question(901, day=day)
    assert guards.used_today(901) == 1
    # Without the exemption the same counter refuses, and refusing does not change it.
    assert guards.take_daily_question(901, limit=1) is None
    assert guards.used_today(901) == 1
    # A limit of 0 turns the TA off for users, not for admins.
    assert guards.take_daily_question(901, limit=0, unlimited=True) == day


@pytest.mark.django_db
def test_admin_keeps_asking_after_daily_limit_and_full_budget(api_client: APIClient) -> None:
    admin, admin_token = _admin("unladmin2")
    user, user_token = _create_user(email="unluser2@example.com", nickname="unluser2")
    _use_all_questions(admin)

    with _full_budget_proxy() as upstream:
        events = _ask(api_client, admin_token)
        assert [name for name, _ in events] == ["meta", "token", "sources", "done"]
        assert [path for path, _ in upstream.bodies] == ["/internal/embed", "/internal/chat/stream"]
        assert all(body["budget_exempt"] is True for _, body in upstream.bodies)
        assert guards.used_today(admin.id) == LIMIT + 1

        # A user with questions left is refused by the budget, and gets the question back.
        upstream.bodies.clear()
        events = _ask(api_client, user_token)
        assert [name for name, _ in events] == ["error"]
        assert events[0][1]["code"] == ErrorCode.AI_BUDGET_EXCEEDED.value
        assert [path for path, _ in upstream.bodies] == ["/internal/embed"]
        assert guards.used_today(user.id) == 0

        # A user without questions left is refused before ai-proxy is called.
        upstream.bodies.clear()
        _use_all_questions(user)
        events = _ask(api_client, user_token)
        assert events[0][1]["code"] == ErrorCode.AI_BUDGET_EXCEEDED.value
        assert upstream.bodies == []
        assert guards.used_today(user.id) == LIMIT


@pytest.mark.django_db
def test_admin_async_stream_is_also_exempt() -> None:
    admin, _ = _admin("unladmin3")

    async def read(stream: Any) -> bytes:
        return "".join([chunk async for chunk in stream]).encode()

    with _full_budget_proxy() as upstream:
        prepared = chat.prepare_ta_chat(
            user=admin,
            experiment_slug=None,
            conversation_id=None,
            message="교착 상태가 뭐예요?",
            hint_level=1,
            simulator_state=None,
            is_async=True,
        )
        events = _parse_sse(async_to_sync(read)(prepared.stream))
    assert [name for name, _ in events] == ["meta", "token", "sources", "done"]
    assert upstream.bodies[-1][0] == "/internal/chat/stream"
    assert upstream.bodies[-1][1]["budget_exempt"] is True


@pytest.mark.django_db
def test_request_body_cannot_ask_for_the_exemption(api_client: APIClient) -> None:
    user, token = _create_user(email="unluser3@example.com", nickname="unluser3")
    with _full_budget_proxy() as upstream:
        events = _ask(
            api_client,
            token,
            budget_exempt=True,
            unlimited=True,
            role="admin",
            is_staff=True,
            simulator_state={"type": "cpu_scheduler", "budget_exempt": True},
        )
        assert events[0][1]["code"] == ErrorCode.AI_BUDGET_EXCEEDED.value
        assert upstream.bodies and all("budget_exempt" not in b for _, b in upstream.bodies)

        _use_all_questions(user)
        events = _ask(api_client, token, budget_exempt=True, unlimited=True)
        assert events[0][1]["code"] == ErrorCode.AI_BUDGET_EXCEEDED.value
        assert guards.used_today(user.id) == LIMIT


@pytest.mark.django_db
def test_demoted_admin_is_limited_from_the_next_request(api_client: APIClient) -> None:
    admin, token = _admin("unladmin4")
    _use_all_questions(admin)
    with _full_budget_proxy() as upstream:
        assert _ask(api_client, token)[-1][0] == "done"

        User.objects.set_role(admin, UserRole.USER)
        upstream.bodies.clear()
        events = _ask(api_client, token)  # same access token
        assert [name for name, _ in events] == ["error"]
        assert upstream.bodies == []

        # With questions left again, the budget applies too.
        get_redis().delete(guards.ai_usage_key(admin.id))
        events = _ask(api_client, token)
        assert events[0][1]["code"] == ErrorCode.AI_BUDGET_EXCEEDED.value
        assert "budget_exempt" not in upstream.bodies[0][1]


@pytest.mark.django_db
def test_admin_is_still_rate_limited_per_minute(api_client: APIClient) -> None:
    _user, token = _admin("unladmin5")
    with _full_budget_proxy(), override_settings(AI_USER_RPM=1):
        assert _ask(api_client, token)[-1][0] == "done"
        res = api_client.post(
            "/api/v1/ta/chat",
            data={"message": "한 번 더", "hint_level": 1},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
    assert res.status_code == 429
    assert res.json()["error"]["code"] == ErrorCode.RATE_LIMITED.value


@pytest.mark.django_db
def test_ai_usage_tells_the_screen_that_admin_is_unlimited(api_client: APIClient) -> None:
    admin, token = _admin("unladmin6")
    get_redis().set(guards.ai_usage_key(admin.id), str(LIMIT + 5), ex=60)
    get_redis().set(guards.ai_budget_key(), "1000", ex=60)

    def usage() -> dict[str, Any]:
        res = api_client.get("/api/v1/me/ai-usage", HTTP_AUTHORIZATION=f"Bearer {token}")
        assert res.status_code == 200
        return res.json()["data"]

    with override_settings(
        LLM_MODE="mock",
        LLM_MOCK_SCENARIO="ok",
        AI_USER_DAILY_LIMIT=LIMIT,
        AI_DAILY_BUDGET_TOKENS=1000,
    ):
        assert usage() == {
            "used_today": LIMIT + 5,
            "daily_limit": LIMIT,
            "remaining": LIMIT,
            "unlimited": True,
            "ai_mode": "mock",
            "budget_exceeded": True,
        }
        with override_settings(AI_USER_DAILY_LIMIT=0):
            assert usage()["remaining"] > 0

        User.objects.set_role(admin, UserRole.USER)
        demoted = usage()
        assert (demoted["unlimited"], demoted["remaining"]) == (False, 0)


def test_budget_check_exemption_ignores_the_real_budget_only() -> None:
    get_redis().set(guards.ai_budget_key(), "1000", ex=60)
    with override_settings(LLM_MODE="live", LLM_MOCK_SCENARIO="ok", AI_DAILY_BUDGET_TOKENS=1000):
        assert guards.is_budget_exceeded() is True
        assert guards.is_budget_exceeded(exempt=True) is False
    # The mock scenario exists to show the "budget exceeded" screen, so it applies to everyone.
    with override_settings(LLM_MODE="mock", LLM_MOCK_SCENARIO="budget_exceeded"):
        assert guards.is_budget_exceeded(exempt=True) is True


def test_internal_requests_carry_the_exemption_only_when_set() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={})

    transport = httpx.MockTransport(handler)
    messages = [{"role": "user", "content": "hi"}]
    proxy.chat(messages, transport=transport)
    proxy.embed(["q"], purpose="query", transport=transport)
    proxy.chat(messages, budget_exempt=True, transport=transport)
    proxy.embed(["q"], purpose="query", budget_exempt=True, transport=transport)
    # Omitted, not false: an older ai-proxy rejects unknown fields with a 400.
    assert ["budget_exempt" in body for body in bodies] == [False, False, True, True]
    assert bodies[2]["budget_exempt"] is True and bodies[3]["budget_exempt"] is True

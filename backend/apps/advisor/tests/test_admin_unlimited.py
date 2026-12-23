"""Admins are not refused by the daily advisor runs or the global AI budget."""

from __future__ import annotations

from typing import Any
from unittest import mock

import pytest

from apps.accounts.models import User, UserRole
from apps.advisor import services
from apps.advisor.models import AgentRunStatus, Assignment
from apps.advisor.tests.helpers import make_attempt, make_user, seed_lab_fixture
from apps.advisor.tests.test_agent_llm import _tool_call_reply
from apps.assistant import proxy as ai_proxy
from apps.assistant.guards import ai_budget_key
from apps.common.exceptions import ServiceUnavailable
from apps.common.redis import get_redis


def _admin() -> User:
    return User.objects.set_role(make_user(verified=True), UserRole.ADMIN)


def _wrong_attempt(user: User, *, linked: bool = True) -> int:
    suite = (
        seed_lab_fixture()
        if linked
        else seed_lab_fixture(question_misconception=None, misconceptions=[])
    )
    return make_attempt(user=user, question=suite["question"], is_correct=False).id


def _assign_reply() -> dict[str, Any]:
    return _tool_call_reply(
        "assign_task",
        {
            "misconception": "FCFS가 항상 빠르다",
            "reason": "대기 시간을 비교해 보세요.",
            "config": {"algorithm": "FCFS", "quantum": 4},
        },
    )


@pytest.mark.django_db
def test_admin_runs_past_the_daily_limit_and_runs_are_counted(settings: Any) -> None:
    settings.ADVISOR_USER_DAILY_RUNS = 1
    admin, user = _admin(), make_user(verified=True)
    for person in (admin, user):
        assert services.run_for_attempt(_wrong_attempt(person)).status == AgentRunStatus.COMPLETED

    assert services.run_for_attempt(_wrong_attempt(admin)).status == AgentRunStatus.COMPLETED
    assert services.daily_runs_used(admin.id) == 2
    refused = services.run_for_attempt(_wrong_attempt(user))
    assert (refused.status, refused.reason) == (AgentRunStatus.SKIPPED, "daily_limit")
    assert services.daily_runs_used(user.id) == 1

    # Demoted: the runs already counted apply at once.
    User.objects.set_role(admin, UserRole.USER)
    refused = services.run_for_attempt(_wrong_attempt(admin))
    assert refused.reason == "daily_limit"
    assert services.daily_runs_used(admin.id) == 2


@pytest.mark.django_db
@pytest.mark.parametrize("linked", [True, False])
def test_admin_gets_an_assignment_when_the_budget_is_used_up(settings: Any, linked: bool) -> None:
    settings.LLM_MODE = "live"
    settings.AI_DAILY_BUDGET_TOKENS = 1000
    get_redis().set(ai_budget_key(), "1000", ex=300)
    admin, user = _admin(), make_user(verified=True)

    with mock.patch.object(ai_proxy, "chat", side_effect=[_assign_reply()]) as chat:
        result = services.run_for_attempt(_wrong_attempt(admin, linked=linked))
        assert result.status == AgentRunStatus.COMPLETED
        assert Assignment.objects.filter(user=admin).count() == 1
        assert chat.call_count == (0 if linked else 1)
        assert all(call.kwargs["budget_exempt"] is True for call in chat.call_args_list)

        refused = services.run_for_attempt(_wrong_attempt(user, linked=linked))
    assert (refused.status, refused.reason) == (AgentRunStatus.SKIPPED, "budget_exceeded")
    assert services.daily_runs_used(user.id) == 0
    # Django only reads the budget; ai-proxy adds what the admin used.
    assert get_redis().get(ai_budget_key()) in ("1000", b"1000")


@pytest.mark.django_db
def test_user_llm_run_never_asks_for_the_exemption(settings: Any) -> None:
    settings.LLM_MODE = "live"
    with mock.patch.object(ai_proxy, "chat", side_effect=[_assign_reply()]) as chat:
        result = services.run_for_attempt(_wrong_attempt(make_user(verified=True), linked=False))
    assert result.status == AgentRunStatus.COMPLETED
    assert "budget_exempt" not in chat.call_args.kwargs


@pytest.mark.django_db
def test_admin_run_is_refunded_when_the_model_is_unavailable(settings: Any) -> None:
    settings.LLM_MODE = "live"
    settings.ADVISOR_USER_DAILY_RUNS = 1
    admin = _admin()
    for _ in range(2):
        services.take_daily_run(admin.id, unlimited=True)
    with mock.patch.object(ai_proxy, "chat", side_effect=ServiceUnavailable()):
        with pytest.raises(ServiceUnavailable):
            services.run_for_attempt(_wrong_attempt(admin, linked=False))
    assert services.daily_runs_used(admin.id) == 2

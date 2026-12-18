from __future__ import annotations

import json
import logging
from typing import Any
from unittest import mock

import pytest
from celery.exceptions import Retry

from apps.advisor import services, tasks
from apps.advisor.models import AgentRun, AgentRunStatus, Assignment
from apps.advisor.tests.helpers import (
    DEFAULT_CPU_CONFIG,
    make_attempt,
    make_user,
    seed_lab_fixture,
)
from apps.assistant import proxy as ai_proxy
from apps.common.exceptions import ApiError, ErrorCode, ServiceUnavailable
from apps.common.redis import get_redis, rkey
from apps.labs.models import Concept, ConceptOrigin, ConceptPrerequisite


def _tool_call_reply(
    name: str,
    args: dict[str, Any],
    *,
    call_id: str = "call_1",
    tokens_in: int = 100,
    tokens_out: int = 40,
) -> dict[str, Any]:
    return {
        "content": "",
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
            }
        ],
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "model": "mock",
        "latency_ms": 12,
        "reasoning_tokens": 0,
    }


@pytest.mark.django_db
def test_llm_tool_loop_builds_config_and_assigns_task(caplog: pytest.LogCaptureFixture) -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None, misconceptions=[])
    prereq = Concept.objects.create(
        slug="process-state",
        name="프로세스 상태",
        building=suite["building"],
        origin=ConceptOrigin.CONTENT,
    )
    ConceptPrerequisite.objects.create(concept=suite["concept"], prerequisite=prereq)
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer="FCFS")

    secret_marker = "RAW_LLM_PROMPT_SENTINEL_VALUE"
    replies = [
        _tool_call_reply("get_learning_history", {}, call_id="c1", tokens_in=50, tokens_out=20),
        _tool_call_reply("get_wrong_answers", {}, call_id="c2", tokens_in=60, tokens_out=20),
        _tool_call_reply("get_prerequisites", {}, call_id="c3", tokens_in=60, tokens_out=20),
        _tool_call_reply(
            "build_simulator_config",
            {"config": {"algorithm": "FCFS", "quantum": 4}},
            call_id="c4",
            tokens_in=80,
            tokens_out=30,
        ),
        _tool_call_reply(
            "assign_task",
            {
                "misconception": "FCFS는 항상 공정하고 빠르다",
                "reason": (
                    f"{secret_marker} FCFS는 긴 작업 뒤에 짧은 작업이 대기하는 호위 효과가 "
                    "생길 수 있어요."
                ),
            },
            call_id="c5",
            tokens_in=90,
            tokens_out=40,
        ),
    ]

    with caplog.at_level(logging.DEBUG):
        with mock.patch.object(ai_proxy, "chat", side_effect=replies) as mock_chat:
            result = services.run_for_attempt(attempt.id)

    assert mock_chat.call_count == 5
    assert result.status == AgentRunStatus.COMPLETED
    assert result.tokens == (50 + 20) + (60 + 20) + (60 + 20) + (80 + 30) + (90 + 40)

    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.misconception_id is None
    assert assignment.misconception == "FCFS는 항상 공정하고 빠르다"
    assert "FCFS는 항상 공정하고 빠르다" in assignment.reason
    assert assignment.simulator_config == {
        **DEFAULT_CPU_CONFIG,
        "algorithm": "FCFS",
        "quantum": 4,
    }

    run = AgentRun.objects.get(pk=result.agent_run_id)
    assert run.status == AgentRunStatus.COMPLETED
    assert run.tokens == result.tokens
    # Never leak raw prompt/response text into logs or step summaries.
    assert secret_marker not in caplog.text
    assert secret_marker not in json.dumps(run.steps, ensure_ascii=False)


@pytest.mark.django_db
def test_llm_json_content_fallback_and_config_fallback() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None, misconceptions=[])
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer="RR")

    # Step 1 returns invalid config via JSON content; Step 2 assigns -> falls back to base config.
    replies = [
        {
            "content": json.dumps(
                {"tool": "build_simulator_config", "args": {"config": {"quantum": 999}}}
            ),
            "tool_calls": [],
            "tokens_in": 40,
            "tokens_out": 20,
            "model": "mock",
        },
        {
            "content": json.dumps(
                {
                    "tool": "assign_task",
                    "args": {
                        "misconception": "퀀텀이 크면 문맥 교환이 없어 항상 유리하다",
                        "reason": "기본 설정으로 직접 실험해 봐요.",
                    },
                }
            ),
            "tool_calls": [],
            "tokens_in": 45,
            "tokens_out": 25,
            "model": "mock",
        },
    ]

    with mock.patch.object(ai_proxy, "chat", side_effect=replies):
        result = services.run_for_attempt(attempt.id)

    assert result.status == AgentRunStatus.COMPLETED
    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.simulator_config == DEFAULT_CPU_CONFIG
    assert "퀀텀이 크면 문맥 교환이 없어 항상 유리하다" in assignment.reason


@pytest.mark.django_db
def test_llm_exhausting_five_steps_marks_failed_and_records_dlq() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None, misconceptions=[])
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    replies = [
        _tool_call_reply("search_experiments", {}, call_id=f"c{i}", tokens_in=30, tokens_out=10)
        for i in range(5)
    ]

    with mock.patch.object(ai_proxy, "chat", side_effect=replies) as mock_chat:
        result = services.run_for_attempt(attempt.id)

    assert mock_chat.call_count == 5
    assert result.status == AgentRunStatus.FAILED
    assert result.reason == "exhausted"
    assert result.tokens == 200
    assert Assignment.objects.filter(user=user).count() == 0

    run = AgentRun.objects.get(pk=result.agent_run_id)
    assert run.status == AgentRunStatus.FAILED
    assert run.reason == "exhausted"
    assert run.tokens == 200
    assert get_redis().llen(rkey("dlq", services.ADVISOR_RUN_TASK_NAME)) >= 1


@pytest.mark.django_db
def test_llm_budget_exceeded_429_skips_and_refunds_daily_run() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None, misconceptions=[])
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    exc = ApiError(
        status_code=429,
        code=ErrorCode.AI_BUDGET_EXCEEDED,
        message="오늘 전체 AI 예산에 도달했어요.",
    )
    with mock.patch.object(ai_proxy, "chat", side_effect=exc):
        result = services.run_for_attempt(attempt.id)

    assert result.status == AgentRunStatus.SKIPPED
    assert result.reason == "budget_exceeded"
    assert services.daily_runs_used(user.id) == 0
    assert get_redis().llen(rkey("dlq", services.ADVISOR_RUN_TASK_NAME)) == 0


@pytest.mark.django_db
def test_llm_transient_503_refunds_daily_run_and_celery_task_retries_then_dlq() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None, misconceptions=[])
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    exc = ServiceUnavailable(
        code=ErrorCode.AI_UNAVAILABLE,
        message="AI 서비스에 연결할 수 없어요.",
        details={"reason": "timeout"},
    )

    # First retry attempt (retries=0 < 3) should request countdown=2 and refund daily run.
    with (
        mock.patch.object(ai_proxy, "chat", side_effect=exc),
        mock.patch.object(
            tasks.run_for_attempt_task, "retry", side_effect=Retry("retry-1")
        ) as mock_retry,
    ):
        tasks.run_for_attempt_task.push_request(retries=0)
        try:
            with pytest.raises(Retry):
                tasks.run_for_attempt_task.run(attempt.id)
        finally:
            tasks.run_for_attempt_task.pop_request()

    mock_retry.assert_called_once()
    assert mock_retry.call_args.kwargs["countdown"] == 2
    assert services.daily_runs_used(user.id) == 0

    # Exhausted retries (retries=3) should write DLQ and record failed AgentRun.
    with mock.patch.object(ai_proxy, "chat", side_effect=exc):
        tasks.run_for_attempt_task.push_request(retries=3)
        try:
            with pytest.raises(ServiceUnavailable):
                tasks.run_for_attempt_task.run(attempt.id)
        finally:
            tasks.run_for_attempt_task.pop_request()

    assert get_redis().llen(rkey("dlq", services.ADVISOR_RUN_TASK_NAME)) >= 1
    assert AgentRun.objects.filter(user=user, status=AgentRunStatus.FAILED).exists()

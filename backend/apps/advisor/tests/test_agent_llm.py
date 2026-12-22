from __future__ import annotations

import json
import logging
from typing import Any
from unittest import mock

import pytest
from celery.exceptions import Retry
from django.db import OperationalError

from apps.advisor import agent, services, tasks
from apps.advisor.models import AgentRun, AgentRunStatus, Assignment, ReviewSchedule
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
from apps.quizzes.models import Question, QuestionKind, QuestionSource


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
def test_mock_mode_no_misconception_skips_llm_without_dlq_or_daily_run(
    settings: Any,
) -> None:
    """M1: Mock mode is rule-based only (06-ai §0) — never call LLM when no misconception."""
    settings.LLM_MODE = "mock"
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None)
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer="RR")

    ai_proxy_mock_reply = {
        "content": "[목업 응답 #1] 'CPU 스케줄링'에 대한 핵심 개념을 확인해 보세요.",
        "tool_calls": [],
        "tokens_in": 120,
        "tokens_out": 40,
        "model": "mock",
        "latency_ms": 5,
        "reasoning_tokens": 0,
    }
    with mock.patch.object(ai_proxy, "chat", return_value=ai_proxy_mock_reply) as mock_chat:
        result = services.run_for_attempt(attempt.id)

    mock_chat.assert_not_called()
    assert result.status == AgentRunStatus.SKIPPED
    assert result.reason == "mock_no_misconception"
    assert result.reviews_updated == 1
    assert ReviewSchedule.objects.filter(user=user, concept=suite["concept"]).exists()
    assert Assignment.objects.filter(user=user).count() == 0
    assert services.daily_runs_used(user.id) == 0
    assert get_redis().llen(rkey("dlq", services.ADVISOR_RUN_TASK_NAME)) == 0
    run = AgentRun.objects.get(pk=result.agent_run_id)
    assert run.status == AgentRunStatus.SKIPPED
    assert run.reason == "mock_no_misconception"


@pytest.mark.django_db
def test_mock_mode_unlinked_wrong_answers_do_not_block_linked_assignment(
    settings: Any,
) -> None:
    """M1 (p1b): Multiple unlinked wrong answers in mock mode must not burn daily runs."""
    settings.LLM_MODE = "mock"
    settings.ADVISOR_USER_DAILY_RUNS = 2
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception="rr-always-faster")
    exp = suite["experiment"]

    q_unlinked_1 = Question.objects.create(
        experiment=exp,
        key="q-unlinked-1",
        kind=QuestionKind.CHOICE,
        body="연결 없는 문제 1",
        choices=["A", "B"],
        answer="A",
        misconception=None,
        source=QuestionSource.CONTENT,
        verified=True,
    )
    q_unlinked_2 = Question.objects.create(
        experiment=exp,
        key="q-unlinked-2",
        kind=QuestionKind.CHOICE,
        body="연결 없는 문제 2",
        choices=["A", "B"],
        answer="A",
        misconception=None,
        source=QuestionSource.CONTENT,
        verified=True,
    )

    with mock.patch.object(ai_proxy, "chat") as mock_chat:
        r1 = services.run_for_attempt(
            make_attempt(user=user, question=q_unlinked_1, is_correct=False, answer="B").id
        )
        r2 = services.run_for_attempt(
            make_attempt(user=user, question=q_unlinked_2, is_correct=False, answer="B").id
        )
        assert r1.status == AgentRunStatus.SKIPPED
        assert r1.reason == "mock_no_misconception"
        assert r2.status == AgentRunStatus.SKIPPED
        assert r2.reason == "mock_no_misconception"
        assert services.daily_runs_used(user.id) == 0

        r3 = services.run_for_attempt(
            make_attempt(user=user, question=suite["question"], is_correct=False, answer="RR").id
        )

    mock_chat.assert_not_called()
    assert r3.status == AgentRunStatus.COMPLETED
    assert r3.assignment_id is not None
    assert Assignment.objects.filter(user=user).count() == 1
    assert services.daily_runs_used(user.id) == 1
    assert AgentRun.objects.filter(user=user, status=AgentRunStatus.FAILED).count() == 0


@pytest.mark.django_db
def test_llm_tool_loop_builds_config_and_assigns_task(
    caplog: pytest.LogCaptureFixture,
    settings: Any,
) -> None:
    settings.LLM_MODE = "live"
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
    # The misconception is stored separately and is not prepended to the LLM guidance.
    assert "FCFS는 항상 공정하고 빠르다" not in assignment.reason
    assert assignment.reason == (
        f"{secret_marker} FCFS는 긴 작업 뒤에 짧은 작업이 대기하는 호위 효과가 생길 수 있어요."
    )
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
def test_llm_json_content_fallback_and_config_fallback(settings: Any) -> None:
    settings.LLM_MODE = "live"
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
    assert assignment.misconception == "퀀텀이 크면 문맥 교환이 없어 항상 유리하다"
    # quantum 999 was rejected, so the model's text is replaced by guidance for the base config.
    assert assignment.reason == (
        "과제 실험에서 시뮬레이터를 직접 돌려 보고, 결과가 처음 예상한 것과 같은지 확인해 봐요."
    )


@pytest.mark.django_db
def test_llm_exhausting_five_steps_marks_failed_and_records_dlq(settings: Any) -> None:
    settings.LLM_MODE = "live"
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
def test_llm_budget_exceeded_429_skips_and_refunds_daily_run(settings: Any) -> None:
    settings.LLM_MODE = "live"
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
def test_llm_transient_503_refunds_daily_run_and_celery_task_retries_then_dlq(
    settings: Any,
) -> None:
    settings.LLM_MODE = "live"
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

    # Exhausted retries (retries=3) write DLQ and persist step/token summary in AgentRun (N4).
    final_replies = [
        _tool_call_reply("get_learning_history", {}, call_id="c1", tokens_in=80, tokens_out=30),
        exc,
    ]
    with mock.patch.object(ai_proxy, "chat", side_effect=final_replies):
        tasks.run_for_attempt_task.push_request(retries=3)
        try:
            with pytest.raises(ServiceUnavailable):
                tasks.run_for_attempt_task.run(attempt.id)
        finally:
            tasks.run_for_attempt_task.pop_request()

    assert get_redis().llen(rkey("dlq", services.ADVISOR_RUN_TASK_NAME)) >= 1
    failed_run = AgentRun.objects.filter(user=user, status=AgentRunStatus.FAILED).latest("id")
    assert failed_run.tokens == 110
    assert failed_run.steps[0]["tool"] == "task_failure"
    assert failed_run.steps[0]["output"]["steps_completed"] >= 3


@pytest.mark.django_db
def test_llm_steps_sanitize_long_keys_and_unverified_misconception_id(settings: Any) -> None:
    """L2 (p7): Long model keys and invalid misconception_id must never bloat AgentRun.steps."""
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None)
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    long_key = "IGNORE PREVIOUS " + ("x" * 3000)
    bad_misc_id = "y" * 4000
    huge_config = {long_key: 1, **{f"k{i:02d}": i for i in range(15)}}
    replies = [
        _tool_call_reply(
            "build_simulator_config",
            {"config": huge_config, "misconception_id": bad_misc_id},
            call_id=f"c{i}",
        )
        for i in range(5)
    ]

    with mock.patch.object(ai_proxy, "chat", side_effect=replies):
        result = services.run_for_attempt(attempt.id)

    assert result.status == AgentRunStatus.FAILED
    run = AgentRun.objects.get(pk=result.agent_run_id)
    serialized = json.dumps(run.steps, ensure_ascii=False)
    assert len(serialized) < 4096
    assert ("x" * 100) not in serialized
    assert ("y" * 100) not in serialized

    build_steps = [s for s in run.steps if s["tool"] == "build_simulator_config"]
    assert len(build_steps) == 5
    for step in build_steps:
        assert len(step["output"]["keys"]) == 10
        assert all(len(k) <= 64 for k in step["output"]["keys"])
        assert step["output"]["misconception_id"] == "invalid"


@pytest.mark.django_db
def test_llm_assign_task_does_not_reuse_other_misconception_config(settings: Any) -> None:
    """L3 (p8): Config built for misconception 'a' must not attach to chosen misconception 'b'."""
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = seed_lab_fixture(
        question_misconception=None,
        misconceptions=[
            {"id": "a", "text": "오개념 A", "config": {"algorithm": "FCFS"}},
            {"id": "b", "text": "오개념 B", "config": {"algorithm": "SJF"}},
        ],
    )
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    replies = [
        _tool_call_reply(
            "build_simulator_config",
            {"config": {"quantum": 7}, "misconception_id": "a"},
            call_id="c1",
        ),
        _tool_call_reply(
            "assign_task",
            {"misconception_id": "b", "reason": "오개념 B를 시뮬레이터로 확인해 봐요."},
            call_id="c2",
        ),
    ]

    with mock.patch.object(ai_proxy, "chat", side_effect=replies):
        result = services.run_for_attempt(attempt.id)

    assert result.status == AgentRunStatus.COMPLETED
    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.misconception_id == "b"
    assert assignment.simulator_config == {**DEFAULT_CPU_CONFIG, "algorithm": "SJF"}


@pytest.mark.django_db
def test_llm_429_followed_by_db_error_does_not_double_refund_daily_run(settings: Any) -> None:
    """N1 (p4): 429 refund + subsequent DB error must not refund the daily slot twice."""
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite1 = seed_lab_fixture(question_misconception="rr-always-faster")
    suite2 = seed_lab_fixture(question_misconception=None, misconceptions=[])

    r1 = services.run_for_attempt(
        make_attempt(user=user, question=suite1["question"], is_correct=False).id
    )
    assert r1.status == AgentRunStatus.COMPLETED
    assert services.daily_runs_used(user.id) == 1

    attempt2 = make_attempt(user=user, question=suite2["question"], is_correct=False)
    budget_exc = ApiError(
        status_code=429,
        code=ErrorCode.AI_BUDGET_EXCEEDED,
        message="오늘 전체 AI 예산에 도달했어요.",
    )
    with (
        mock.patch.object(ai_proxy, "chat", side_effect=budget_exc),
        mock.patch.object(services, "_record_run", side_effect=OperationalError("db write failed")),
    ):
        with pytest.raises(OperationalError):
            services.run_for_attempt(attempt2.id)

    assert services.daily_runs_used(user.id) == 1


@pytest.mark.django_db
def test_llm_strips_nul_and_control_chars_from_assignment_text(settings: Any) -> None:
    """N3 (p6): NUL and control characters in LLM strings are stripped before DB save."""
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None, misconceptions=[])
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    replies = [
        _tool_call_reply(
            "assign_task",
            {
                "misconception": "오개념\x00\x01테스트",
                "reason": "배너\x00\x07\t안내\n문구",
            },
            call_id="c1",
        )
    ]

    with mock.patch.object(ai_proxy, "chat", side_effect=replies):
        result = services.run_for_attempt(attempt.id)

    assert result.status == AgentRunStatus.COMPLETED
    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert "\x00" not in (assignment.misconception or "")
    assert "\x01" not in (assignment.misconception or "")
    assert "\x00" not in assignment.reason
    assert "\x07" not in assignment.reason
    assert assignment.misconception == "오개념테스트"
    assert "배너 안내 문구" in assignment.reason


@pytest.mark.django_db
def test_llm_caps_tool_calls_per_single_response_at_five(settings: Any) -> None:
    """N5: Single LLM response with >5 tool calls executes only the first 5."""
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None, misconceptions=[])
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    many_calls = [
        {
            "id": f"call_{i}",
            "type": "function",
            "function": {"name": "get_learning_history", "arguments": "{}"},
        }
        for i in range(8)
    ]
    replies = [
        {
            "content": "",
            "tool_calls": many_calls,
            "tokens_in": 100,
            "tokens_out": 50,
            "model": "live",
        },
        _tool_call_reply(
            "assign_task",
            {"misconception": "오개념", "reason": "오개념 확인 과제"},
            call_id="final_call",
        ),
    ]

    captured_messages: list[list[dict[str, Any]]] = []

    def fake_chat(messages: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        del kwargs
        captured_messages.append(list(messages))
        return replies[len(captured_messages) - 1]

    with mock.patch.object(ai_proxy, "chat", side_effect=fake_chat):
        result = services.run_for_attempt(attempt.id)

    assert result.status == AgentRunStatus.COMPLETED
    run = AgentRun.objects.get(pk=result.agent_run_id)
    history_steps = [s for s in run.steps if s["tool"] == "get_learning_history"]
    trunc_steps = [s for s in run.steps if s["tool"] == "tool_calls_truncated"]
    assert len(history_steps) == 5
    assert len(trunc_steps) == 1
    assert trunc_steps[0]["output"] == {"limit": 5, "dropped": 3}

    # Verify assistant tool_calls and tool result messages stay aligned (5 each).
    second_turn_msgs = captured_messages[1]
    assistant_msgs = [m for m in second_turn_msgs if m.get("role") == "assistant"]
    tool_msgs = [m for m in second_turn_msgs if m.get("role") == "tool"]
    assert len(assistant_msgs[0]["tool_calls"]) == 5
    assert len(tool_msgs) == 5


@pytest.mark.django_db
def test_llm_build_config_with_arbitrary_misconception_id_kept_when_no_options(
    settings: Any,
) -> None:
    """R1: When experiment has no options, valid config with arbitrary id stays in last_valid."""
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None, misconceptions=[])
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    replies = [
        _tool_call_reply(
            "build_simulator_config",
            {"config": {"quantum": 7}, "misconception_id": "rr-guess"},
            call_id="c1",
        ),
        _tool_call_reply(
            "assign_task",
            {"misconception": "퀀텀 오개념", "reason": "직접 실험으로 확인해 봐요."},
            call_id="c2",
        ),
    ]

    with mock.patch.object(ai_proxy, "chat", side_effect=replies):
        result = services.run_for_attempt(attempt.id)

    assert result.status == AgentRunStatus.COMPLETED
    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.misconception_id is None
    assert assignment.simulator_config == {**DEFAULT_CPU_CONFIG, "quantum": 7}

    run = AgentRun.objects.get(pk=result.agent_run_id)
    build_steps = [s for s in run.steps if s["tool"] == "build_simulator_config"]
    assert len(build_steps) == 1
    assert build_steps[0]["output"]["valid"] is True
    assert build_steps[0]["output"]["misconception_id"] == "invalid"


@pytest.mark.django_db
def test_llm_config_with_nul_or_control_chars_rejected_and_falls_back_without_db_error(
    settings: Any,
) -> None:
    """R2: NUL/control chars inside build or inline config are rejected and fall back cleanly."""
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None, misconceptions=[])
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    replies = [
        _tool_call_reply(
            "build_simulator_config",
            {
                "config": {
                    "processes": [{"id": "P\x001", "arrival": 0, "burst": 4}],
                }
            },
            call_id="c1",
        ),
        _tool_call_reply(
            "assign_task",
            {
                "misconception": "프로세스 순서 오개념",
                "reason": "기본 설정으로 확인해 봐요.",
                "config": {
                    "processes": [{"id": "P\x072", "arrival": 0, "burst": 5}],
                },
            },
            call_id="c2",
        ),
    ]

    with mock.patch.object(ai_proxy, "chat", side_effect=replies):
        result = services.run_for_attempt(attempt.id)

    assert result.status == AgentRunStatus.COMPLETED
    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.simulator_config == DEFAULT_CPU_CONFIG

    run = AgentRun.objects.get(pk=result.agent_run_id)
    build_steps = [s for s in run.steps if s["tool"] == "build_simulator_config"]
    assert len(build_steps) == 3
    assert build_steps[0]["output"]["valid"] is False
    assert build_steps[1]["input"]["source"] == "llm_inline"
    assert build_steps[1]["output"]["valid"] is False
    assert build_steps[2]["input"]["source"] == "fallback_base_config"
    assert build_steps[2]["output"]["valid"] is True


@pytest.mark.django_db
def test_llm_rejected_config_replaces_reason_with_applied_settings(settings: Any) -> None:
    """The model's text describes the rejected config, so it must not be shown with another one."""
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = seed_lab_fixture(
        question_misconception=None,
        misconceptions=[
            {
                "id": "sjf",
                "text": "SJF가 항상 가장 짧다",
                "config": {**DEFAULT_CPU_CONFIG, "algorithm": "SJF"},
            }
        ],
    )
    llm_reason = "퀀텀을 0으로 맞춘 RR에서 대기 시간을 비교해 봐요."

    # (a) no usable content config -> base config, generic guidance
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)
    args = {"misconception": "퀀텀 오개념", "reason": llm_reason, "config": {"quantum": 0}}
    with mock.patch.object(ai_proxy, "chat", side_effect=[_tool_call_reply("assign_task", args)]):
        result = services.run_for_attempt(attempt.id)
    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.simulator_config == DEFAULT_CPU_CONFIG
    assert "퀀텀" not in assignment.reason
    assert "시뮬레이터를 직접 돌려 보고" in assignment.reason

    # (b) the chosen misconception's content config is applied -> guidance names that setting
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)
    args = {"misconception_id": "sjf", "reason": llm_reason, "config": {"quantum": 0}}
    with mock.patch.object(ai_proxy, "chat", side_effect=[_tool_call_reply("assign_task", args)]):
        result = services.run_for_attempt(attempt.id)
    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.simulator_config == {**DEFAULT_CPU_CONFIG, "algorithm": "SJF"}
    assert assignment.reason.startswith("과제 실험은 알고리즘 SJF 설정으로 열려요.")

    # (c) a later valid config clears the flag -> the model's text is kept
    other = seed_lab_fixture(question_misconception=None, misconceptions=[])
    attempt = make_attempt(user=user, question=other["question"], is_correct=False)
    replies = [
        _tool_call_reply("build_simulator_config", {"config": {"quantum": 0}}),
        _tool_call_reply("build_simulator_config", {"config": {"quantum": 1}}),
        _tool_call_reply("assign_task", {"misconception": "오개념", "reason": "퀀텀 1을 봐요."}),
    ]
    with mock.patch.object(ai_proxy, "chat", side_effect=replies):
        result = services.run_for_attempt(attempt.id)
    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.simulator_config == {**DEFAULT_CPU_CONFIG, "quantum": 1}
    assert assignment.reason == "퀀텀 1을 봐요."


@pytest.mark.django_db
@pytest.mark.parametrize("extra", [{}, {"misconception": "  "}, {"misconception_id": ""}])
def test_llm_assignment_always_has_misconception_text(settings: Any, extra: dict[str, Any]) -> None:
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None)
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer="RR")

    reply = _tool_call_reply("assign_task", {"reason": "직접 돌려 봐요.", **extra})
    with mock.patch.object(ai_proxy, "chat", side_effect=[reply]) as mock_chat:
        result = services.run_for_attempt(attempt.id)

    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.misconception_id is None
    assert assignment.misconception == (
        "「평균 대기 시간이 가장 짧은 알고리즘은?」의 답으로 'RR' 선택지를 골랐어요"
    )
    # The tool schema and the system prompt both ask for one of the two fields.
    tools = {t["function"]["name"]: t["function"] for t in mock_chat.call_args.kwargs["tools"]}
    assert "하나는 반드시 넣으세요" in tools["assign_task"]["description"]
    assert "하나를 반드시 넣으세요" in mock_chat.call_args.args[0][0]["content"]


@pytest.mark.django_db
def test_llm_path_never_shows_question_key(settings: Any) -> None:
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = seed_lab_fixture(question_misconception=None, misconceptions=[])
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer="RR")

    replies = [
        _tool_call_reply("get_wrong_answers", {}, call_id="c1"),
        _tool_call_reply(
            "assign_task",
            {
                "misconception": "Q1 문제에서 RR이 항상 빠르다고 생각함",
                "reason": "q1에서 고른 답을 떠올리며 문항 q2도 다시 봐요.",
            },
            call_id="c2",
        ),
    ]
    with mock.patch.object(ai_proxy, "chat", side_effect=replies) as mock_chat:
        result = services.run_for_attempt(attempt.id)

    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.reason == "예측 문제에서 고른 답을 떠올리며 예측 문제도 다시 봐요."
    assert assignment.misconception == "예측 문제에서 RR이 항상 빠르다고 생각함"
    # The model never receives the key either (task payload and get_wrong_answers result).
    messages = mock_chat.call_args.args[0]
    for message in messages:
        if message["role"] in ("user", "tool"):
            assert "q1" not in message["content"]
            assert "question_key" not in message["content"]


@pytest.mark.parametrize(
    "text",
    [
        "SQ3R 방식",
        "seq1 값",
        "퀀텀 1로 돌려 봐요",
        "q=1일 때",
        # A bare capital Q + number means something else.
        "MLFQ의 Q0 큐에서 기다려요",
        "사분위수 Q1은 25%예요",
        # Code
        "q1.append(x)를 불러요",
        "q1 = deque()",
        "q1[0]을 꺼내요",
        "SELECT * FROM q1",
        "FAQ1, q1_total, q1q2",
    ],
)
def test_question_key_replacement_keeps_other_words(text: str) -> None:
    assert agent._clean_card_text(text, max_chars=300) == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("q1은 다시 봐요", "예측 문제는 다시 봐요"),
        ("q1이 헷갈려요", "예측 문제가 헷갈려요"),
        ("q1을 다시 봐요", "예측 문제를 다시 봐요"),
        ("q1과 비교해요", "예측 문제와 비교해요"),
        ("q3으로 돌아가요", "예측 문제로 돌아가요"),
        ("q2는 q2가 q2를 q2와 q2로", "예측 문제는 예측 문제가 예측 문제를 예측 문제와 예측 문제로"),
        ("q10에서", "예측 문제에서"),
        ("q1번 문항은", "예측 문제는"),
        ("q1번을", "예측 문제를"),
        ("q1 번갈아", "예측 문제 번갈아"),
        ("틀린 답(q1)을 봐요.", "틀린 답(예측 문제)을 봐요."),
        ("예측 문제 q1에서", "예측 문제에서"),
        ("예측 q1을", "예측 문제를"),
        ("예측 퀴즈 Q2를", "예측 문제를"),
        ("Q1 문항이 어려워요", "예측 문제가 어려워요"),
        ("문제 Q1으로", "예측 문제로"),
    ],
)
def test_question_key_replacement_fits_particle_and_prefix(text: str, expected: str) -> None:
    assert agent._clean_card_text(text, max_chars=300) == expected


CHECK_TAIL = " 시뮬레이터를 돌려 결과 수치가 처음 예상한 것과 같은지 확인해 봐요."


def _run_with_replies(attempt_id: int, replies: list[dict[str, Any]]) -> Assignment:
    with mock.patch.object(ai_proxy, "chat", side_effect=replies):
        result = services.run_for_attempt(attempt_id)
    return Assignment.objects.get(pk=result.assignment_id)


def _seed_cpu_scheduling() -> dict[str, Any]:
    """``cpu-scheduling`` as content sync stores it, with a question that has no misconception."""
    base = {**DEFAULT_CPU_CONFIG, "algorithm": "FCFS"}
    return seed_lab_fixture(
        question_misconception=None,
        base_config=base,
        misconceptions=[
            {
                "id": "sjf-always-optimal",
                "text": "SJF는 도착 시간과 상관없이 항상 평균 대기 시간이 가장 짧다",
                "config": {**base, "algorithm": "SJF"},
            }
        ],
    )


@pytest.mark.django_db
@pytest.mark.parametrize("built_for", [{}, {"misconception_id": "unknown-id"}])
def test_llm_valid_config_not_applied_replaces_reason_cpu_scheduling(
    settings: Any, built_for: dict[str, str]
) -> None:
    """Built (and accepted) without the chosen id, so the content config opens instead."""
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = _seed_cpu_scheduling()
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer="RR")

    assignment = _run_with_replies(
        attempt.id,
        [
            _tool_call_reply(
                "build_simulator_config",
                {"config": {"algorithm": "RR", "quantum": 1}, **built_for},
            ),
            _tool_call_reply(
                "assign_task",
                {
                    "misconception_id": "sjf-always-optimal",
                    "reason": "RR 퀀텀 1에서 문맥 교환이 늘어나는지 보세요.",
                },
            ),
        ],
    )
    assert assignment.simulator_config == {**DEFAULT_CPU_CONFIG, "algorithm": "SJF"}
    assert assignment.reason == f"과제 실험은 알고리즘 SJF 설정으로 열려요.{CHECK_TAIL}"


@pytest.mark.django_db
def test_llm_valid_config_not_applied_replaces_reason_process_and_thread(settings: Any) -> None:
    """Panel lab ``process-and-thread`` q2: the model's own steps are not the ones that open."""
    settings.LLM_MODE = "live"
    schema_path = settings.BASE_DIR.parent / "docs/openapi/schemas/experiment-types" / "panel.json"
    content_steps = [
        {"title": "스택을 공유하면 생기는 일", "body": "복귀 주소가 덮어써져요."},
        {"title": "독립 영역과 공유 영역 구분", "body": "스택과 레지스터는 따로 가져요."},
    ]
    user = make_user(verified=True)
    suite = seed_lab_fixture(
        question_misconception=None,
        experiment_type_key="panel",
        config_schema=json.loads(schema_path.read_text(encoding="utf-8")),
        base_config={"steps": [{"title": "1단계: 프로그램에서 프로세스로", "body": "본문"}]},
        misconceptions=[
            {
                "id": "thread-shares-stack",
                "text": "같은 프로세스의 스레드들은 스택 영역까지 모두 공유한다",
                "config": {"steps": content_steps},
            }
        ],
    )
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer=False)

    model_steps = [{"title": "모델이 만든 단계", "body": "본문"}]
    assignment = _run_with_replies(
        attempt.id,
        [
            _tool_call_reply("build_simulator_config", {"config": {"steps": model_steps}}),
            _tool_call_reply(
                "assign_task",
                {
                    "misconception_id": "thread-shares-stack",
                    "reason": "「모델이 만든 단계」를 읽어 보세요.",
                },
            ),
        ],
    )
    assert assignment.simulator_config == {"steps": content_steps}
    assert assignment.reason == (
        "과제 실험에서 「스택을 공유하면 생기는 일」 → 「독립 영역과 공유 영역 구분」 단계를 "
        "차례로 읽으며, 처음 고른 답과 어디가 다른지 확인해 봐요."
    )


@pytest.mark.django_db
def test_llm_non_object_inline_config_counts_as_rejected(settings: Any) -> None:
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = _seed_cpu_scheduling()
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer="RR")

    assignment = _run_with_replies(
        attempt.id,
        [
            _tool_call_reply(
                "assign_task",
                {
                    "misconception_id": "sjf-always-optimal",
                    "reason": "퀀텀 1에서 확인해 보세요.",
                    "config": "quantum=1",
                },
            )
        ],
    )
    assert assignment.simulator_config == {**DEFAULT_CPU_CONFIG, "algorithm": "SJF"}
    assert assignment.reason == f"과제 실험은 알고리즘 SJF 설정으로 열려요.{CHECK_TAIL}"
    run = AgentRun.objects.get(user=user)
    inline_step = next(s for s in run.steps if s["input"].get("source") == "llm_inline")
    assert inline_step["output"] == {"valid": False, "errors": 1}


@pytest.mark.django_db
def test_llm_config_in_refused_assign_call_still_counts_as_last_request(settings: Any) -> None:
    """The first assign_task is refused (unknown id); its config is never applied."""
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = _seed_cpu_scheduling()
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer="RR")

    args = {"reason": "퀀텀 1에서 확인해 보세요."}
    assignment = _run_with_replies(
        attempt.id,
        [
            _tool_call_reply(
                "assign_task", {**args, "misconception_id": "nope", "config": {"quantum": 1}}
            ),
            _tool_call_reply("assign_task", {**args, "misconception_id": "sjf-always-optimal"}),
        ],
    )
    assert assignment.reason == f"과제 실험은 알고리즘 SJF 설정으로 열려요.{CHECK_TAIL}"


@pytest.mark.django_db
def test_llm_reason_is_kept_when_applied_config_is_the_requested_one(settings: Any) -> None:
    settings.LLM_MODE = "live"
    user = make_user(verified=True)
    suite = _seed_cpu_scheduling()
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer="RR")

    # Built without the id, but identical to the content config that opens.
    reason = "SJF로 돌려 P1이 끝나는 시각을 보세요."
    assignment = _run_with_replies(
        attempt.id,
        [
            _tool_call_reply("build_simulator_config", {"config": {"algorithm": "SJF"}}),
            _tool_call_reply(
                "assign_task", {"misconception_id": "sjf-always-optimal", "reason": reason}
            ),
        ],
    )
    assert assignment.simulator_config == {**DEFAULT_CPU_CONFIG, "algorithm": "SJF"}
    assert assignment.reason == reason

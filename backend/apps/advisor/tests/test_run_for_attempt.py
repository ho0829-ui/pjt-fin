from __future__ import annotations

from unittest import mock

import pytest

from apps.advisor import services
from apps.advisor.models import (
    AgentRun,
    AgentRunStatus,
    Assignment,
    AssignmentStatus,
    ReviewSchedule,
)
from apps.advisor.tests.helpers import (
    DEFAULT_CPU_CONFIG,
    make_attempt,
    make_user,
    seed_lab_fixture,
)
from apps.assistant import proxy as ai_proxy
from apps.assistant.guards import ai_budget_key
from apps.common.redis import get_redis, rkey
from apps.labs.models import ExperimentStatus, ExperimentTypeKey


@pytest.mark.django_db
def test_assigns_from_misconception_config_without_llm() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture()
    attempt = make_attempt(
        user=user,
        question=suite["question"],
        is_correct=False,
        answer="RR",
    )

    with mock.patch.object(ai_proxy, "chat") as mock_chat:
        result = services.run_for_attempt(attempt.id)

    mock_chat.assert_not_called()
    assert result.status == AgentRunStatus.COMPLETED
    assert result.assignment_id is not None
    assert result.reviews_updated == 1

    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.user_id == user.id
    assert assignment.experiment_id == suite["experiment"].id
    assert assignment.status == AssignmentStatus.ASSIGNED
    assert assignment.misconception_id == "rr-always-faster"
    assert assignment.misconception == "RR이 항상 SJF보다 평균 대기 시간이 짧다"
    # T3 shows the misconception on its own line; the guidance says what to check instead.
    assert "RR이 항상 SJF보다 평균 대기 시간이 짧다" not in assignment.reason
    assert assignment.reason == (
        "퀴즈에서 'RR' 선택지를 골랐어요. 과제 실험은 타임 퀀텀 1 설정으로 열려요. "
        "시뮬레이터를 돌려 결과 수치가 처음 예상한 것과 같은지 확인해 봐요."
    )
    assert "q1" not in assignment.reason
    assert assignment.simulator_config == {
        **DEFAULT_CPU_CONFIG,
        "algorithm": "RR",
        "quantum": 1,
    }
    assert assignment.due_at is not None

    run = AgentRun.objects.get(pk=result.agent_run_id)
    assert run.status == AgentRunStatus.COMPLETED
    assert run.tokens == 0
    assert any(step["tool"] == "build_simulator_config" for step in run.steps)
    assert any(step["tool"] == "assign_task" for step in run.steps)


@pytest.mark.django_db
def test_reason_describes_only_changed_settings_of_synced_full_config() -> None:
    """Content sync stores the full merged config in ``misconceptions[].config``."""
    user = make_user(verified=True)
    suite = seed_lab_fixture(
        misconceptions=[
            {
                "id": "sjf-always-optimal",
                "text": "SJF가 항상 가장 짧다",
                "config": {**DEFAULT_CPU_CONFIG, "algorithm": "SJF"},
            }
        ],
        question_misconception="sjf-always-optimal",
    )
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer="SJF")

    result = services.run_for_attempt(attempt.id)

    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.simulator_config == {**DEFAULT_CPU_CONFIG, "algorithm": "SJF"}
    assert assignment.reason == (
        "퀴즈에서 'SJF' 선택지를 골랐어요. 과제 실험은 알고리즘 SJF 설정으로 열려요. "
        "시뮬레이터를 돌려 결과 수치가 처음 예상한 것과 같은지 확인해 봐요."
    )


@pytest.mark.django_db
def test_schema_validation_failure_falls_back_to_base_config() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture(
        misconceptions=[
            {
                "id": "bad-quantum",
                "text": "타임 퀀텀이 0이면 가장 빠르다",
                "config": {"quantum": 0},  # violates minimum: 1
            }
        ],
        question_misconception="bad-quantum",
    )
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False, answer="RR")

    with mock.patch.object(ai_proxy, "chat") as mock_chat:
        result = services.run_for_attempt(attempt.id)

    mock_chat.assert_not_called()
    assert result.status == AgentRunStatus.COMPLETED
    assignment = Assignment.objects.get(pk=result.assignment_id)
    assert assignment.simulator_config == DEFAULT_CPU_CONFIG
    assert "타임 퀀텀이 0이면 가장 빠르다" not in assignment.reason
    # The rejected override (quantum 0) is not described; generic "what to check" guidance only.
    assert "quantum" not in assignment.reason
    assert "퀀텀" not in assignment.reason
    assert assignment.reason.startswith("퀴즈에서 'RR' 선택지를 골랐어요. ")
    assert "시뮬레이터를 직접 돌려 보고" in assignment.reason

    run = AgentRun.objects.get(pk=result.agent_run_id)
    build_steps = [s for s in run.steps if s["tool"] == "build_simulator_config"]
    assert len(build_steps) == 2
    assert build_steps[0]["output"]["valid"] is False
    assert build_steps[1]["input"]["source"] == "fallback_base_config"
    assert build_steps[1]["output"]["valid"] is True


@pytest.mark.django_db
def test_schema_validation_failure_and_broken_fallback_records_failed_and_dlq() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture(
        base_config={"algorithm": "INVALID", "quantum": 0, "processes": []},
        misconceptions=[
            {
                "id": "bad-both",
                "text": "잘못된 설정 오개념",
                "config": {"quantum": -5},
            }
        ],
        question_misconception="bad-both",
    )
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    result = services.run_for_attempt(attempt.id)
    assert result.status == AgentRunStatus.FAILED
    assert result.reason == "invalid_config"
    assert Assignment.objects.filter(user=user).count() == 0

    run = AgentRun.objects.get(pk=result.agent_run_id)
    assert run.status == AgentRunStatus.FAILED
    assert run.reason == "invalid_config"
    assert get_redis().llen(rkey("dlq", services.ADVISOR_RUN_TASK_NAME)) >= 1


@pytest.mark.django_db
def test_duplicate_assigned_misconception_is_skipped_until_done() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture()
    a1 = make_attempt(user=user, question=suite["question"], is_correct=False)
    a2 = make_attempt(user=user, question=suite["question"], is_correct=False)

    r1 = services.run_for_attempt(a1.id)
    assert r1.status == AgentRunStatus.COMPLETED
    assert services.daily_runs_used(user.id) == 1

    r2 = services.run_for_attempt(a2.id)
    assert r2.status == AgentRunStatus.SKIPPED
    assert r2.reason == "duplicate"
    assert Assignment.objects.filter(user=user).count() == 1
    # Duplicate pre-check skips before consuming another daily run.
    assert services.daily_runs_used(user.id) == 1

    # Once completed, a new wrong attempt can create a new assignment.
    services.mark_assignment_done(user=user, assignment_id=r1.assignment_id)
    a3 = make_attempt(user=user, question=suite["question"], is_correct=False)
    r3 = services.run_for_attempt(a3.id)
    assert r3.status == AgentRunStatus.COMPLETED
    assert Assignment.objects.filter(user=user).count() == 2


@pytest.mark.django_db
def test_daily_run_limit_skips_assignment_but_still_updates_sm2(settings: object) -> None:
    settings.ADVISOR_USER_DAILY_RUNS = 1
    user = make_user(verified=True)
    suite1 = seed_lab_fixture()
    suite2 = seed_lab_fixture()

    a1 = make_attempt(user=user, question=suite1["question"], is_correct=False)
    a2 = make_attempt(user=user, question=suite2["question"], is_correct=False)

    r1 = services.run_for_attempt(a1.id)
    assert r1.status == AgentRunStatus.COMPLETED

    r2 = services.run_for_attempt(a2.id)
    assert r2.status == AgentRunStatus.SKIPPED
    assert r2.reason == "daily_limit"
    assert r2.reviews_updated == 1
    assert ReviewSchedule.objects.filter(user=user, concept=suite2["concept"]).exists()
    assert Assignment.objects.filter(user=user, experiment=suite2["experiment"]).count() == 0


@pytest.mark.django_db
def test_global_budget_exceeded_skips_assignment(settings: object) -> None:
    settings.AI_DAILY_BUDGET_TOKENS = 1000
    get_redis().set(ai_budget_key(), "1000", ex=300)

    user = make_user(verified=True)
    suite = seed_lab_fixture()
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    result = services.run_for_attempt(attempt.id)
    assert result.status == AgentRunStatus.SKIPPED
    assert result.reason == "budget_exceeded"
    assert result.reviews_updated == 1
    assert Assignment.objects.filter(user=user).count() == 0


@pytest.mark.django_db
def test_cache_toggle_experiment_excluded_from_assignments() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture(
        experiment_type_key=ExperimentTypeKey.CACHE_TOGGLE,
        base_config={"cache_enabled": True},
        config_schema={"type": "object", "properties": {"cache_enabled": {"type": "boolean"}}},
    )
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    result = services.run_for_attempt(attempt.id)
    assert result.status == AgentRunStatus.SKIPPED
    assert result.reason == "cache_toggle_excluded"
    assert result.reviews_updated == 1
    assert Assignment.objects.filter(user=user).count() == 0


@pytest.mark.django_db
def test_draft_experiment_skipped() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture(experiment_status=ExperimentStatus.DRAFT)
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    result = services.run_for_attempt(attempt.id)
    assert result.status == AgentRunStatus.SKIPPED
    assert result.reason == "not_published"
    assert Assignment.objects.filter(user=user).count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("verified", "is_active", "deleted"),
    [
        (False, True, False),
        (True, False, False),
        (True, True, True),
    ],
)
def test_unverified_or_withdrawn_users_skipped_completely(
    verified: bool,
    is_active: bool,
    deleted: bool,
) -> None:
    user = make_user(verified=verified, is_active=is_active, deleted=deleted)
    suite = seed_lab_fixture()
    attempt = make_attempt(user=user, question=suite["question"], is_correct=False)

    result = services.run_for_attempt(attempt.id)
    assert result.status == AgentRunStatus.SKIPPED
    assert result.reason == "not_verified"
    assert result.reviews_updated == 0
    assert ReviewSchedule.objects.filter(user=user).count() == 0
    assert Assignment.objects.filter(user=user).count() == 0
    run = AgentRun.objects.get(pk=result.agent_run_id)
    assert run.status == AgentRunStatus.SKIPPED
    assert run.reason == "not_verified"


@pytest.mark.django_db
def test_missing_attempt_id_skips_safely() -> None:
    result = services.run_for_attempt(99999999)
    assert result.status == AgentRunStatus.SKIPPED
    assert result.reason == "attempt_not_found"
    assert result.agent_run_id is None

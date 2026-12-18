from __future__ import annotations

from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.advisor.models import (
    AgentRun,
    AgentRunStatus,
    Assignment,
    AssignmentStatus,
    ReviewSchedule,
)
from apps.advisor.tests.helpers import (
    DEFAULT_CPU_CONFIG,
    auth_headers,
    make_user,
    seed_lab_fixture,
)


@pytest.mark.django_db
def test_flab_attempt_submission_triggers_advisor_on_commit_end_to_end(
    django_capture_on_commit_callbacks: Any,
    settings: Any,
) -> None:
    """F-LAB POST /questions/{id}/attempts -> on_commit -> advisor.run_for_attempt -> API."""
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.CELERY_TASK_EAGER_PROPAGATES = True

    # Ensure advisor.run_for_attempt task is registered on celery_app before submission.
    import apps.advisor.tasks  # noqa: F401

    user = make_user(verified=True)
    suite = seed_lab_fixture()
    question = suite["question"]
    client = APIClient()

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        submit_res = client.post(
            f"/api/v1/questions/{question.id}/attempts",
            {"answer": "RR", "context": "experiment", "hint_level": 1},
            format="json",
            **auth_headers(user),
        )

    assert submit_res.status_code == 200
    assert submit_res.json()["data"]["is_correct"] is False
    assert submit_res.json()["data"]["saved"] is True
    assert len(callbacks) == 1

    # Verify SM-2 ReviewSchedule, AgentRun, and Assignment were all persisted automatically.
    schedule = ReviewSchedule.objects.get(user=user, concept=suite["concept"])
    assert schedule.streak == 0
    assert schedule.interval_days == 1

    run = AgentRun.objects.get(user=user)
    assert run.status == AgentRunStatus.COMPLETED
    assert run.tokens == 0

    assignment = Assignment.objects.get(user=user)
    assert assignment.status == AssignmentStatus.ASSIGNED
    assert assignment.misconception_id == "rr-always-faster"
    assert assignment.simulator_config == {**DEFAULT_CPU_CONFIG, "algorithm": "RR", "quantum": 1}

    # Verify the created assignment is readable and completable through Advisor APIs.
    list_res = client.get("/api/v1/advisor/assignments?status=assigned", **auth_headers(user))
    assert list_res.status_code == 200
    items = list_res.json()["data"]["assignments"]
    assert len(items) == 1
    assert items[0]["id"] == assignment.id

    detail_res = client.get(f"/api/v1/advisor/assignments/{assignment.id}", **auth_headers(user))
    assert detail_res.status_code == 200
    detail = detail_res.json()["data"]
    assert detail["simulator_config"] == assignment.simulator_config
    assert len(detail["questions"]) == 1
    assert detail["questions"][0]["id"] == question.id
    assert detail["questions"][0]["context"] == "advisor"

    patch_res = client.patch(
        f"/api/v1/advisor/assignments/{assignment.id}",
        {"status": "done"},
        format="json",
        **auth_headers(user),
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["data"]["status"] == "done"

from __future__ import annotations

from datetime import timedelta
from unittest import mock

import pytest
from celery.schedules import crontab
from django.apps import apps as django_apps
from django.conf import settings as django_settings
from django.db import OperationalError

from apps.advisor import services, tasks
from apps.advisor.models import Assignment, AssignmentKind, AssignmentStatus
from apps.advisor.tests.helpers import DEFAULT_CPU_CONFIG, make_user, seed_lab_fixture
from apps.common.redis import get_redis, rkey
from apps.common.time import utc_now


@pytest.mark.django_db
def test_daily_maintenance_expires_overdue_assigned_only_and_skips_missing_semcache() -> None:
    user = make_user(verified=True)
    suite = seed_lab_fixture()
    now = utc_now()

    overdue_assigned = Assignment.objects.create(
        user=user,
        experiment=suite["experiment"],
        kind=AssignmentKind.MISCONCEPTION_LAB,
        simulator_config=DEFAULT_CPU_CONFIG,
        misconception_id="m-overdue",
        misconception="과거 기한 오개념",
        reason="기한이 지난 과제",
        status=AssignmentStatus.ASSIGNED,
        due_at=now - timedelta(minutes=5),
    )
    future_assigned = Assignment.objects.create(
        user=user,
        experiment=suite["experiment"],
        kind=AssignmentKind.MISCONCEPTION_LAB,
        simulator_config=DEFAULT_CPU_CONFIG,
        misconception_id="m-future",
        misconception="미래 기한 오개념",
        reason="아직 기한 남음",
        status=AssignmentStatus.ASSIGNED,
        due_at=now + timedelta(hours=12),
    )
    no_due_assigned = Assignment.objects.create(
        user=user,
        experiment=suite["experiment"],
        kind=AssignmentKind.REVIEW,
        simulator_config=DEFAULT_CPU_CONFIG,
        misconception_id=None,
        misconception=None,
        reason="기한 없는 과제",
        status=AssignmentStatus.ASSIGNED,
        due_at=None,
    )
    overdue_done = Assignment.objects.create(
        user=user,
        experiment=suite["experiment"],
        kind=AssignmentKind.MISCONCEPTION_LAB,
        simulator_config=DEFAULT_CPU_CONFIG,
        misconception_id="m-done",
        misconception="완료된 오개념",
        reason="이미 완료",
        status=AssignmentStatus.DONE,
        due_at=now - timedelta(days=1),
    )

    with mock.patch.object(django_apps, "get_model", side_effect=LookupError("missing")):
        result = services.run_daily_maintenance(now=now)
    assert result.expired_assignments == 1
    assert result.semcache_skipped is True
    assert result.semcache_deleted == 0

    overdue_assigned.refresh_from_db()
    future_assigned.refresh_from_db()
    no_due_assigned.refresh_from_db()
    overdue_done.refresh_from_db()

    assert overdue_assigned.status == AssignmentStatus.EXPIRED
    assert future_assigned.status == AssignmentStatus.ASSIGNED
    assert no_due_assigned.status == AssignmentStatus.ASSIGNED
    assert overdue_done.status == AssignmentStatus.DONE


@pytest.mark.django_db
def test_daily_maintenance_deletes_expired_semcache_when_model_exists() -> None:
    now = utc_now()
    fake_qs = mock.MagicMock()
    fake_qs.delete.return_value = (7, {"assistant.SemanticCache": 7})
    fake_model = mock.MagicMock()
    fake_model.objects.filter.return_value = fake_qs

    with mock.patch.object(django_apps, "get_model", return_value=fake_model) as mock_get_model:
        result = services.run_daily_maintenance(now=now)

    mock_get_model.assert_called_once_with("assistant", "SemanticCache")
    fake_model.objects.filter.assert_called_once_with(expires_at__lt=now)
    fake_qs.delete.assert_called_once()
    assert result.semcache_skipped is False
    assert result.semcache_deleted == 7


@pytest.mark.django_db
def test_daily_maintenance_task_wrapper_and_beat_schedule() -> None:
    schedule = django_settings.CELERY_BEAT_SCHEDULE["advisor-daily-maintenance"]
    assert schedule["task"] == "advisor.daily_maintenance"
    assert schedule["schedule"] == crontab(hour=0, minute=0)
    assert django_settings.CELERY_TIMEZONE == "Asia/Seoul"

    with mock.patch.object(django_apps, "get_model", side_effect=LookupError("missing")):
        output = tasks.daily_maintenance_task.run()
    assert output["expired_assignments"] == 0
    assert output["semcache_skipped"] is True

    # Exhausted transient error records DLQ.
    with mock.patch.object(
        services, "run_daily_maintenance", side_effect=OperationalError("db down")
    ):
        tasks.daily_maintenance_task.push_request(retries=3)
        try:
            with pytest.raises(OperationalError):
                tasks.daily_maintenance_task.run()
        finally:
            tasks.daily_maintenance_task.pop_request()

    assert get_redis().llen(rkey("dlq", services.ADVISOR_DAILY_MAINTENANCE_TASK_NAME)) >= 1

from __future__ import annotations

import json
import logging
import secrets

import pytest
from celery import shared_task
from django.conf import settings
from django.db import transaction

from apps.accounts.models import User
from apps.common.logging import JsonLogFormatter, trace_id_var
from apps.common.redis import get_redis, rkey
from apps.common.tasks import ping, publish_on_commit, record_dlq
from config.celery import app as celery_app

task_logger = logging.getLogger("apps.common.tests.celery_probe")


@shared_task(name="apps.common.tests.log_probe")
def _log_probe_task(email: str) -> str:
    task_logger.warning("send failed for %s", email)
    return "logged"


def test_celery_ping_eager() -> None:
    result = ping.delay()
    assert result.get() == "pong"


def test_celery_reliability_settings() -> None:
    assert settings.CELERY_TASK_ACKS_LATE is True
    assert settings.CELERY_TASK_REJECT_ON_WORKER_LOST is True
    assert settings.CELERY_BROKER_TRANSPORT_OPTIONS["visibility_timeout"] == 3600
    assert settings.CELERY_ACCEPT_CONTENT == ["json"]
    assert settings.CELERY_TASK_SERIALIZER == "json"
    assert settings.CELERY_RESULT_SERIALIZER == "json"
    assert settings.CELERY_BEAT_SCHEDULE_FILENAME == (
        f"/tmp/celerybeat-schedule-{settings.WORKTREE_SLOT}"
    )


def test_celery_setup_logging_preserves_json_formatter_and_redacts_email(
    capsys: pytest.CaptureFixture[str],
) -> None:
    celery_app.log.setup_logging_subsystem()

    root_handlers = logging.getLogger().handlers
    assert root_handlers
    assert any(isinstance(h.formatter, JsonLogFormatter) for h in root_handlers)

    capsys.readouterr()
    _log_probe_task.delay("worker.secret@example.com").get()

    captured = capsys.readouterr().out
    assert "worker.secret@example.com" not in captured
    lines = [json.loads(line) for line in captured.splitlines() if line.strip().startswith("{")]
    probe_lines = [row for row in lines if row.get("logger") == "apps.common.tests.celery_probe"]
    assert len(probe_lines) == 1
    assert probe_lines[0]["message"] == "send failed for ***@***"
    assert probe_lines[0]["trace_id"].startswith("tr_")


@pytest.mark.django_db(transaction=True)
def test_publish_on_commit_propagates_trace_id_and_swallows_broker_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    formatter = JsonLogFormatter()
    token = trace_id_var.set("tr_origin_request_12345")
    try:

        class _BrokenTask:
            name = "broken.task"

            def apply_async(self, *args: object, **kwargs: object) -> None:
                raise ConnectionError("broker down")

        with caplog.at_level(logging.WARNING, logger="apps.common.tests.celery_probe"):
            with transaction.atomic():
                User.objects.create_user(
                    email="commit@example.com",
                    password=secrets.token_urlsafe(12),
                    nickname="commitusr",
                )
                publish_on_commit(_log_probe_task, "inside.task@example.com")
                publish_on_commit(_BrokenTask(), "ignored-error")
                assert caplog.records == []

        probe_records = [
            rec for rec in caplog.records if rec.name == "apps.common.tests.celery_probe"
        ]
        assert len(probe_records) == 1
        parsed = json.loads(formatter.format(probe_records[0]))
        assert parsed["trace_id"] == "tr_origin_request_12345"
        assert "inside.task@example.com" not in parsed["message"]
        assert "***@***" in parsed["message"]

        caplog.clear()
        with pytest.raises(RuntimeError, match="abort"):
            with transaction.atomic():
                publish_on_commit(_log_probe_task, "rolledback@example.com")
                raise RuntimeError("abort")

        assert [rec for rec in caplog.records if rec.name == "apps.common.tests.celery_probe"] == []
    finally:
        trace_id_var.reset(token)


def test_record_dlq_redacts_emails_and_bounds_list() -> None:
    key = rkey("dlq", "unit_task")
    assert key.startswith(settings.REDIS_KEY_PREFIX)

    for idx in range(5):
        size = record_dlq(
            "unit_task",
            {"seq": idx, "user_email": f"user{idx}@example.com", "nested": ["cc@example.org"]},
            ValueError(f"boom-{idx} for admin@example.com"),
            max_len=3,
        )
        assert size <= 3

    raw_entries = get_redis().lrange(key, 0, -1)
    assert len(raw_entries) == 3
    for raw in raw_entries:
        assert "@example.com" not in raw
        assert "@example.org" not in raw

    entries = [json.loads(raw) for raw in raw_entries]
    assert [e["payload"]["seq"] for e in entries] == [4, 3, 2]
    assert entries[0]["payload"]["user_email"] == "***@***"
    assert entries[0]["payload"]["nested"] == ["***@***"]
    assert entries[0]["error"] == "boom-4 for ***@***"
    assert entries[0]["task_name"] == "unit_task"
    assert entries[0]["recorded_at"]

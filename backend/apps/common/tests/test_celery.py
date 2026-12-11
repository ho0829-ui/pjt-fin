from __future__ import annotations

import json
import secrets

import pytest
from django.conf import settings
from django.db import transaction

from apps.accounts.models import User
from apps.common.redis import get_redis, rkey
from apps.common.tasks import ping, publish_on_commit, record_dlq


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


@pytest.mark.django_db(transaction=True)
def test_publish_on_commit_fires_only_after_commit_and_swallows_broker_errors() -> None:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    class _FakeTask:
        name = "fake.task"

        def delay(self, *args: object, **kwargs: object) -> None:
            calls.append((args, kwargs))

    class _BrokenTask:
        name = "broken.task"

        def delay(self, *args: object, **kwargs: object) -> None:
            raise ConnectionError("broker down")

    with transaction.atomic():
        User.objects.create_user(
            email="commit@example.com",
            password=secrets.token_urlsafe(12),
            nickname="commitusr",
        )
        publish_on_commit(_FakeTask(), 42, flag=True)
        publish_on_commit(_BrokenTask(), "ignored-error")
        assert calls == []

    assert calls == [((42,), {"flag": True})]

    calls.clear()
    with pytest.raises(RuntimeError, match="abort"):
        with transaction.atomic():
            publish_on_commit(_FakeTask(), 99)
            raise RuntimeError("abort")

    assert calls == []


def test_record_dlq_stores_bounded_json_under_prefixed_key() -> None:
    key = rkey("dlq", "unit_task")
    assert key.startswith(settings.REDIS_KEY_PREFIX)

    for idx in range(5):
        size = record_dlq("unit_task", {"seq": idx}, ValueError(f"boom-{idx}"), max_len=3)
        assert size <= 3

    entries = [json.loads(raw) for raw in get_redis().lrange(key, 0, -1)]
    assert len(entries) == 3
    assert [e["payload"]["seq"] for e in entries] == [4, 3, 2]
    assert entries[0]["task_name"] == "unit_task"
    assert entries[0]["error"] == "boom-4"
    assert entries[0]["recorded_at"]

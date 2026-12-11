from __future__ import annotations

from apps.common.tasks import ping


def test_celery_ping_eager() -> None:
    result = ping.delay()
    assert result.get() == "pong"

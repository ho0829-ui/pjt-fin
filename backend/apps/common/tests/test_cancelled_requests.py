"""Client-cancelled requests are logged as 499 and never counted as server errors (F-CTRL)."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Iterator
from typing import Any
from unittest import mock

import pytest
from asgiref.testing import ApplicationCommunicator
from django.core.handlers.asgi import ASGIHandler
from django.db import DatabaseError
from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory
from django.urls import path

from apps.common import metrics
from apps.common.middleware import TraceIdMiddleware

SLOW_PATH = "/api/v1/cancel-test/slow"
VIEW_ERROR_PATH = "/api/v1/cancel-test/view-error"
DB_ERROR_PATH = "/api/v1/cancel-test/db-error"

_entered = threading.Event()
_release = threading.Event()


def _slow(request: HttpRequest) -> HttpResponse:
    _entered.set()
    _release.wait(timeout=5)
    return HttpResponse("late")


def _view_error(request: HttpRequest) -> HttpResponse:
    raise RuntimeError("view failed")


def _db_error(request: HttpRequest) -> HttpResponse:
    raise DatabaseError("db failed")


urlpatterns = [
    path(SLOW_PATH.lstrip("/"), _slow),
    path(VIEW_ERROR_PATH.lstrip("/"), _view_error),
    path(DB_ERROR_PATH.lstrip("/"), _db_error),
]


@pytest.fixture(autouse=True)
def _setup(settings: Any) -> Iterator[None]:
    settings.ROOT_URLCONF = __name__
    settings.REQUEST_METRICS_ENABLED = True
    _entered.clear()
    _release.clear()
    metrics.reset_metrics_state_for_tests()
    yield
    _release.set()
    metrics.reset_metrics_state_for_tests()


@pytest.fixture
def counters() -> Iterator[dict[str, int]]:
    """Collect the Redis hash fields each request increments, without touching Redis."""
    counts: dict[str, int] = {}

    def _hincrby(_key: str, field: str, amount: int) -> None:
        counts[field] = counts.get(field, 0) + amount

    client = mock.MagicMock()
    client.pipeline.return_value.hincrby.side_effect = _hincrby
    with mock.patch("apps.common.metrics._get_metrics_redis", return_value=client):
        yield counts


def _communicator(request_path: str) -> ApplicationCommunicator:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "path": request_path,
        "query_string": b"",
        "headers": [(b"host", b"localhost")],
    }
    return ApplicationCommunicator(ASGIHandler(), scope)


def _logged_statuses(caplog: pytest.LogCaptureFixture) -> list[int]:
    return [rec.status for rec in caplog.records if rec.name == "apps.common.access"]  # type: ignore[attr-defined]


async def test_disconnect_through_full_asgi_stack_is_499_not_5xx(
    counters: dict[str, int], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="apps.common.access"):
        communicator = _communicator(SLOW_PATH)
        await communicator.send_input({"type": "http.request", "body": b""})
        assert await asyncio.to_thread(_entered.wait, 5)
        await communicator.send_input({"type": "http.disconnect"})
        await asyncio.sleep(0.05)
        _release.set()
        await communicator.wait(timeout=5)

    assert _logged_statuses(caplog) == [499]
    # Counted as traffic only: no server error and no latency sample.
    assert counters == {"n": 1}


@pytest.mark.parametrize("error_path", [VIEW_ERROR_PATH, DB_ERROR_PATH])
async def test_real_errors_through_full_asgi_stack_stay_5xx(
    error_path: str, counters: dict[str, int], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="apps.common.access"):
        communicator = _communicator(error_path)
        await communicator.send_input({"type": "http.request", "body": b""})
        start = await communicator.receive_output(timeout=5)
        await communicator.receive_output(timeout=5)
        await communicator.wait(timeout=5)

    assert start["status"] == 500
    assert _logged_statuses(caplog) == [500]
    assert counters["n"] == 1
    assert counters["e5xx"] == 1
    assert sum(n for field, n in counters.items() if field.startswith("le:")) == 1


@pytest.mark.parametrize(
    ("error", "status"),
    [(asyncio.CancelledError(), 499), (RuntimeError("middleware failed"), 500)],
)
async def test_exception_is_reraised_in_sync_and_async_chains(
    error: BaseException,
    status: int,
    counters: dict[str, int],
    caplog: pytest.LogCaptureFixture,
) -> None:
    def _sync(request: HttpRequest) -> HttpResponse:
        raise error

    async def _async(request: HttpRequest) -> HttpResponse:
        raise error

    request = RequestFactory().get(SLOW_PATH)
    with caplog.at_level(logging.INFO, logger="apps.common.access"):
        with pytest.raises(type(error)):
            TraceIdMiddleware(_sync)(request)
        with pytest.raises(type(error)):
            await TraceIdMiddleware(_async)(request)

    assert _logged_statuses(caplog) == [status, status]
    assert counters.get("e5xx", 0) == (1 if status == 500 else 0)

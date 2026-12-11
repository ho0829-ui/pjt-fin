from __future__ import annotations

import logging.config
import os
from contextvars import Token
from threading import local
from typing import Any

from celery import Celery, signals

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("config")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

_task_trace_tokens = local()


def _token_stack() -> list[Token[str]]:
    stack = getattr(_task_trace_tokens, "stack", None)
    if stack is None:
        stack = []
        _task_trace_tokens.stack = stack
    return stack


@signals.setup_logging.connect
def _configure_celery_logging(**kwargs: Any) -> None:
    from django.conf import settings

    logging.config.dictConfig(settings.LOGGING)


@signals.task_prerun.connect
def _bind_task_trace_id(task: Any = None, **kwargs: Any) -> None:
    from apps.common.logging import generate_trace_id, trace_id_var

    trace_id: str | None = None
    request = getattr(task, "request", None)
    if request is not None:
        headers = getattr(request, "headers", None)
        if isinstance(headers, dict) and isinstance(headers.get("trace_id"), str):
            trace_id = headers["trace_id"] or None
        if not trace_id:
            req_trace = getattr(request, "trace_id", None)
            if isinstance(req_trace, str) and req_trace:
                trace_id = req_trace
    token = trace_id_var.set(trace_id or generate_trace_id())
    _token_stack().append(token)


@signals.task_postrun.connect
def _unbind_task_trace_id(**kwargs: Any) -> None:
    from apps.common.logging import trace_id_var

    stack = _token_stack()
    if stack:
        trace_id_var.reset(stack.pop())

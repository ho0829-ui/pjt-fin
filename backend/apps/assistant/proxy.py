"""HTTP/SSE client from Django/Celery to internal FastAPI ai-proxy (D47, D52, D61)."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from django.conf import settings

from apps.common.exceptions import ApiError, ErrorCode, ServiceUnavailable, ValidationFailed
from apps.common.logging import REQUEST_ID_HEADER, trace_id_var

logger = logging.getLogger(__name__)

INTERNAL_TOKEN_HEADER = "X-Internal-Token"
CONNECT_TIMEOUT_SEC = 5.0


@dataclass(frozen=True, slots=True)
class ProxyStreamEvent:
    """Single parsed SSE event emitted by ``POST /internal/chat/stream``."""

    event: str
    data: dict[str, Any]


def _proxy_base_url() -> str:
    return str(getattr(settings, "AI_PROXY_URL", "http://localhost:8001")).strip().rstrip("/")


def _proxy_headers() -> dict[str, str]:
    headers: dict[str, str] = {
        INTERNAL_TOKEN_HEADER: str(getattr(settings, "INTERNAL_API_TOKEN", "")).strip(),
    }
    trace_id = trace_id_var.get()
    if trace_id:
        headers[REQUEST_ID_HEADER] = trace_id
    return headers


def _proxy_timeout() -> httpx.Timeout:
    # Must exceed ai-proxy's worst case (non-stream 40 s, llm-check 45 s, first token 25 s) so
    # Django never gives up while ai-proxy is still spending upstream tokens (L5).
    read_sec = float(getattr(settings, "AI_PROXY_TIMEOUT_SEC", 50))
    return httpx.Timeout(timeout=read_sec, connect=CONNECT_TIMEOUT_SEC)


def _extract_error_body(response: httpx.Response) -> tuple[str | None, str | None, dict[str, Any]]:
    try:
        payload = response.json()
    except ValueError:
        return None, None, {}
    err = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(err, dict):
        return None, None, {}
    code = err.get("code") if isinstance(err.get("code"), str) else None
    message = err.get("message") if isinstance(err.get("message"), str) else None
    details = err.get("details") if isinstance(err.get("details"), dict) else {}
    return code, message, details


DEFAULT_UNAVAILABLE_MESSAGE = "AI 서비스에 일시적으로 연결할 수 없어요."
DEFAULT_BUDGET_MESSAGE = "오늘 전체 AI 예산에 도달했어요."
DEFAULT_VALIDATION_MESSAGE = "AI 요청 형식이 올바르지 않아요."


def _raise_for_proxy_response(response: httpx.Response, *, operation: str) -> None:
    """Map ai-proxy errors to common exceptions.

    The ai-proxy message is user-facing only for ``429 AI_BUDGET_EXCEEDED`` and
    ``503 AI_UNAVAILABLE`` (both written for end users). Anything else (403 internal token
    mismatch, 400 request bugs, 500) gets a default message and a code-only log line (L4).
    """
    if 200 <= response.status_code < 300:
        return

    code, message, details = _extract_error_body(response)
    if response.status_code == 429 or code == ErrorCode.AI_BUDGET_EXCEEDED.value:
        user_message = (
            message
            if response.status_code == 429 and code == ErrorCode.AI_BUDGET_EXCEEDED.value
            else None
        )
        raise ApiError(
            status_code=429,
            code=ErrorCode.AI_BUDGET_EXCEEDED,
            message=user_message or DEFAULT_BUDGET_MESSAGE,
            details=details,
        )

    if response.status_code == 400 and code == ErrorCode.VALIDATION_FAILED.value:
        logger.warning("ai-proxy %s rejected the request (code=%s)", operation, code)
        raise ValidationFailed(
            message=DEFAULT_VALIDATION_MESSAGE,
            details=details,
        )

    logger.warning(
        "ai-proxy %s returned HTTP %s (code=%s)",
        operation,
        response.status_code,
        code or "unknown",
    )
    safe_details: dict[str, Any] = {}
    if isinstance(details.get("reason"), str):
        safe_details["reason"] = details["reason"]
    for key in ("expected_dimensions", "actual_dimensions"):
        if isinstance(details.get(key), int):
            safe_details[key] = details[key]
    proxy_unavailable = (
        response.status_code == 503 and code == ErrorCode.AI_UNAVAILABLE.value and message
    )
    raise ServiceUnavailable(
        code=ErrorCode.AI_UNAVAILABLE,
        message=message if proxy_unavailable and message else DEFAULT_UNAVAILABLE_MESSAGE,
        details=safe_details,
    )


def _translate_transport_error(exc: httpx.HTTPError, *, operation: str) -> ServiceUnavailable:
    reason = "timeout" if isinstance(exc, httpx.TimeoutException) else "upstream_error"
    logger.warning("ai-proxy %s transport error (%s)", operation, type(exc).__name__)
    return ServiceUnavailable(
        code=ErrorCode.AI_UNAVAILABLE,
        message="AI 서비스에 연결할 수 없어요. 잠시 후 다시 시도해 주세요.",
        details={"reason": reason},
    )


def _sync_request(
    method: str,
    path: str,
    *,
    operation: str,
    json_body: dict[str, Any] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    with httpx.Client(
        base_url=_proxy_base_url(),
        headers=_proxy_headers(),
        timeout=_proxy_timeout(),
        transport=transport,
    ) as client:
        try:
            response = client.request(method, path, json=json_body)
        except httpx.HTTPError as exc:
            raise _translate_transport_error(exc, operation=operation) from None

    _raise_for_proxy_response(response, operation=operation)
    try:
        data = response.json()
    except ValueError:
        logger.warning("ai-proxy %s returned non-JSON body", operation)
        raise ServiceUnavailable(
            code=ErrorCode.AI_UNAVAILABLE,
            message="AI 서비스 응답을 처리할 수 없어요.",
            details={"reason": "upstream_error"},
        ) from None
    if not isinstance(data, dict):
        raise ServiceUnavailable(
            code=ErrorCode.AI_UNAVAILABLE,
            message="AI 서비스 응답 형식이 올바르지 않아요.",
            details={"reason": "upstream_error"},
        )
    return data


def _set_budget_exempt(body: dict[str, Any], budget_exempt: bool) -> None:
    """Ask ai-proxy not to refuse on the daily budget (admins; tokens are still counted).

    Sent only when true: an ai-proxy without this field rejects unknown fields with a 400, so
    other users keep working while the two services are deployed one after the other.
    """
    if budget_exempt is True:
        body["budget_exempt"] = True


def get_embed_model(*, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    """Query current embedding model & dimension (``GET /internal/embed``)."""
    return _sync_request("GET", "/internal/embed", operation="get_embed_model", transport=transport)


def embed(
    texts: Sequence[str],
    *,
    purpose: Literal["content", "query"] = "content",
    budget_exempt: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Generate embeddings via ``POST /internal/embed``."""
    body: dict[str, Any] = {"texts": list(texts), "purpose": purpose}
    _set_budget_exempt(body, budget_exempt)
    return _sync_request(
        "POST",
        "/internal/embed",
        operation="embed",
        json_body=body,
        transport=transport,
    )


def chat(
    messages: Sequence[Mapping[str, Any]],
    *,
    max_tokens: int = 512,
    temperature: float | None = None,
    tools: Sequence[Mapping[str, Any]] | None = None,
    tool_choice: Any = None,
    response_format: Mapping[str, Any] | None = None,
    reasoning_effort: str | None = None,
    budget_exempt: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Single-shot or tool-calling completion via ``POST /internal/chat`` (for advisor).

    ``reasoning_effort`` (``none``/``low``/``medium``/``high``/``xhigh``) overrides the proxy's
    ``LLM_REASONING_EFFORT`` for this call; ``None`` keeps the proxy default. The response
    includes ``reasoning_tokens`` (0 when the model reports none).
    """
    body: dict[str, Any] = {
        "messages": [dict(m) for m in messages],
        "max_tokens": int(max_tokens),
    }
    if temperature is not None:
        body["temperature"] = float(temperature)
    if tools is not None:
        body["tools"] = [dict(t) for t in tools]
    if tool_choice is not None:
        body["tool_choice"] = tool_choice
    if response_format is not None:
        body["response_format"] = dict(response_format)
    if reasoning_effort is not None:
        body["reasoning_effort"] = reasoning_effort
    _set_budget_exempt(body, budget_exempt)
    return _sync_request(
        "POST",
        "/internal/chat",
        operation="chat",
        json_body=body,
        transport=transport,
    )


def llm_check(*, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    """Run GMS 5-item connection check via ``GET /internal/llm-check``."""
    return _sync_request("GET", "/internal/llm-check", operation="llm_check", transport=transport)


async def stream_chat(
    messages: Sequence[Mapping[str, Any]],
    *,
    max_tokens: int = 512,
    temperature: float | None = None,
    mock_reply: str | None = None,
    budget_exempt: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> AsyncIterator[ProxyStreamEvent]:
    """Stream SSE events from ``POST /internal/chat/stream``.

    Closing or breaking out of this async iterator immediately closes the upstream HTTP stream
    so ``ai-proxy`` cancels GMS generation and settles partial budget usage.
    """
    body: dict[str, Any] = {
        "messages": [dict(m) for m in messages],
        "max_tokens": int(max_tokens),
    }
    if temperature is not None:
        body["temperature"] = float(temperature)
    if mock_reply is not None:
        body["mock_reply"] = mock_reply
    _set_budget_exempt(body, budget_exempt)

    async with httpx.AsyncClient(
        base_url=_proxy_base_url(),
        headers=_proxy_headers(),
        timeout=_proxy_timeout(),
        transport=transport,
    ) as client:
        try:
            async with client.stream("POST", "/internal/chat/stream", json=body) as response:
                if response.status_code >= 400:
                    await response.aread()
                    _raise_for_proxy_response(response, operation="stream_chat")

                event_name: str | None = None
                data_lines: list[str] = []

                async for line in response.aiter_lines():
                    if line == "":
                        if event_name is not None and data_lines:
                            raw_data = "\n".join(data_lines)
                            try:
                                parsed = json.loads(raw_data)
                            except ValueError:
                                parsed = {"raw": raw_data}
                            if isinstance(parsed, dict):
                                yield ProxyStreamEvent(event=event_name, data=parsed)
                        event_name = None
                        data_lines = []
                    elif line.startswith("event:"):
                        event_name = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        data_lines.append(line.split(":", 1)[1].strip())

                if event_name is not None and data_lines:
                    raw_data = "\n".join(data_lines)
                    try:
                        parsed = json.loads(raw_data)
                    except ValueError:
                        parsed = {"raw": raw_data}
                    if isinstance(parsed, dict):
                        yield ProxyStreamEvent(event=event_name, data=parsed)
        except httpx.HTTPError as exc:
            raise _translate_transport_error(exc, operation="stream_chat") from None

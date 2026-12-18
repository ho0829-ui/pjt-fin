"""Fake OpenAI-compatible HTTP server backed by httpx.MockTransport (ported from v1)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx


class TrackingSSEByteStream(httpx.AsyncByteStream):
    """Async SSE byte stream that records aclose() and supports slow/failing tails."""

    def __init__(
        self,
        encoded_events: list[bytes],
        *,
        first_delay_sec: float = 0.0,
        after_first_delay_sec: float = 0.0,
        fail_after_first: Exception | None = None,
    ) -> None:
        self._encoded_events = encoded_events
        self._first_delay_sec = first_delay_sec
        self._after_first_delay_sec = after_first_delay_sec
        self._fail_after_first = fail_after_first
        self.closed: bool = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        if self._first_delay_sec > 0:
            await asyncio.sleep(self._first_delay_sec)
        for idx, event in enumerate(self._encoded_events):
            if idx > 0:
                if self._after_first_delay_sec > 0:
                    await asyncio.sleep(self._after_first_delay_sec)
                if self._fail_after_first is not None:
                    raise self._fail_after_first
            yield event

    async def aclose(self) -> None:
        self.closed = True


StatusSpec = int | Literal["connect_error", "timeout"]
ErrorStyle = Literal["openai", "gms"]

# Distinctive upstream message text: tests assert it never reaches responses or logs.
UPSTREAM_SECRET_MESSAGE = "UPSTREAM-RAW-MESSAGE do-not-leak https://upstream-host.invalid/v1"


def openai_error_body(
    *,
    message: str = UPSTREAM_SECRET_MESSAGE,
    type_: str = "invalid_request_error",
    param: str | None = None,
    code: str | None = None,
) -> dict[str, Any]:
    """Standard OpenAI error body: {"error": {message, type, param, code}}."""
    return {"error": {"message": message, "type": type_, "param": param, "code": code}}


def gms_error_body(
    status: int,
    *,
    message: str = UPSTREAM_SECRET_MESSAGE,
    type_: str = "invalid_request_error",
    param: str | None = None,
    code: str | None = None,
    wrapped: bool = True,
) -> dict[str, Any]:
    """GMS-wrapped error body observed live.

    ``{"message": "[OpenAI 에러] ...", "statusCode": 400, "error": {"error": {...}}}``; GMS-own
    errors (e.g. ``GET /models`` 500) carry only ``{"message": "[GMS 에러] ...", "statusCode"}``.
    """
    if not wrapped:
        return {"message": f"[GMS 에러] {message}", "statusCode": status}
    return {
        "message": f"[OpenAI 에러] {message}",
        "statusCode": status,
        "error": openai_error_body(message=message, type_=type_, param=param, code=code),
    }


EmbedMode = Literal[
    "support_dimensions",
    "reject_dimensions_return_1536",
    "reject_dimensions_return_3072",
    "return_3072",
]


@dataclass
class RecordedRequest:
    method: str
    path: str
    headers: dict[str, str]
    body: dict[str, Any] | None


@dataclass
class FakeOpenAIServer:
    models_status: StatusSpec = 200
    models_error_body: dict[str, Any] | None = None
    chat_error_body: dict[str, Any] | None = None
    embed_error_body: dict[str, Any] | None = None

    # Reasoning-model emulation (GMS chat models): hidden reasoning consumes up to this many
    # tokens of max_completion_tokens first unless reasoning_effort == "none"; if nothing is
    # left, content is "" with finish_reason=length.
    chat_reasoning_tokens: int = 0
    # Reject reasoning_effort with a GMS-wrapped 400 (param=reasoning_effort).
    reject_reasoning_effort: bool = False
    reject_reasoning_effort_code: str = "unsupported_parameter"
    chat_status: StatusSpec | list[StatusSpec] = 200
    embed_status: StatusSpec | list[StatusSpec] = 200

    chat_text: str = "pong"
    chat_model: str = "gpt-4o-mini"
    chat_tool_calls: list[dict[str, Any]] | None = None
    chat_include_usage: bool = True

    stream_chunks: list[str] = field(default_factory=lambda: ["안녕", "하세요", "!"])
    stream_include_usage: bool = True
    stream_reject_options: bool = False
    stream_reject_status: int = 400
    stream_first_delay_sec: float = 0.0
    stream_after_first_delay_sec: float = 0.0
    stream_fail_after_first: Exception | None = None

    embed_model: str = "text-embedding-3-small"
    embed_mode: EmbedMode = "support_dimensions"
    embed_default_dim_without_param: int = 1536
    embed_reject_status: int = 400

    requests: list[RecordedRequest] = field(default_factory=list)
    opened_streams: list[TrackingSSEByteStream] = field(default_factory=list)
    _chat_calls: int = 0
    _embed_calls: int = 0

    def _pop_status(self, spec: StatusSpec | list[StatusSpec], idx: int) -> StatusSpec:
        if isinstance(spec, list):
            return spec[min(idx, len(spec) - 1)]
        return spec

    def _maybe_error(
        self,
        request: httpx.Request,
        status: StatusSpec,
        error_body: dict[str, Any] | None = None,
    ) -> httpx.Response | None:
        if status == "connect_error":
            raise httpx.ConnectError("simulated connect failure", request=request)
        if status == "timeout":
            raise httpx.ReadTimeout("simulated timeout", request=request)
        if status != 200:
            return httpx.Response(
                status,
                json=(
                    error_body
                    if error_body is not None
                    else {"error": {"message": f"upstream error {status}", "type": "server_error"}}
                ),
            )
        return None

    def _reasoning_used(self, body: dict[str, Any]) -> tuple[int, bool]:
        """Return (reasoning tokens spent, whether any completion budget remains for content)."""
        if self.chat_reasoning_tokens <= 0 or body.get("reasoning_effort") == "none":
            return 0, True
        cap = body.get("max_completion_tokens")
        if not isinstance(cap, int):
            return self.chat_reasoning_tokens, True
        used = min(cap, self.chat_reasoning_tokens)
        return used, cap > used

    def _handle_models(self, request: httpx.Request) -> httpx.Response:
        err = self._maybe_error(request, self.models_status, self.models_error_body)
        if err is not None:
            return err
        return httpx.Response(
            200,
            json={"object": "list", "data": [{"id": self.chat_model, "object": "model"}]},
        )

    def _handle_chat(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        status = self._pop_status(self.chat_status, self._chat_calls)
        self._chat_calls += 1
        err = self._maybe_error(request, status, self.chat_error_body)
        if err is not None:
            return err

        if self.reject_reasoning_effort and "reasoning_effort" in body:
            return httpx.Response(
                400,
                json=gms_error_body(
                    400,
                    param="reasoning_effort",
                    code=self.reject_reasoning_effort_code,
                ),
            )
        reasoning_used, has_room = self._reasoning_used(body)

        if body.get("stream"):
            if self.stream_reject_options and "stream_options" in body:
                return httpx.Response(
                    self.stream_reject_status,
                    json=gms_error_body(
                        self.stream_reject_status,
                        param="stream_options",
                        code="unsupported_parameter",
                    ),
                )

            lines: list[str] = []
            for idx, piece in enumerate(self.stream_chunks if has_room else []):
                chunk = {
                    "id": "chatcmpl-stream",
                    "object": "chat.completion.chunk",
                    "created": 1700000000,
                    "model": self.chat_model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": (
                                {"role": "assistant", "content": piece}
                                if idx == 0
                                else {"content": piece}
                            ),
                            "finish_reason": None,
                        }
                    ],
                }
                lines.append(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n")

            final_chunk: dict[str, Any] = {
                "id": "chatcmpl-stream",
                "object": "chat.completion.chunk",
                "created": 1700000000,
                "model": self.chat_model,
                "choices": [
                    {"index": 0, "delta": {}, "finish_reason": "stop" if has_room else "length"}
                ],
            }
            if self.stream_include_usage and body.get("stream_options", {}).get("include_usage"):
                completion = (7 if has_room else 0) + reasoning_used
                final_chunk["usage"] = {
                    "prompt_tokens": 11,
                    "completion_tokens": completion,
                    "total_tokens": 11 + completion,
                }
                if reasoning_used:
                    final_chunk["usage"]["completion_tokens_details"] = {
                        "reasoning_tokens": reasoning_used
                    }
            lines.append(f"data: {json.dumps(final_chunk, ensure_ascii=False)}\n\n")
            lines.append("data: [DONE]\n\n")
            byte_stream = TrackingSSEByteStream(
                [line.encode("utf-8") for line in lines],
                first_delay_sec=self.stream_first_delay_sec,
                after_first_delay_sec=self.stream_after_first_delay_sec,
                fail_after_first=self.stream_fail_after_first,
            )
            self.opened_streams.append(byte_stream)
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream; charset=utf-8"},
                stream=byte_stream,
            )

        msg_obj: dict[str, Any] = {
            "role": "assistant",
            "content": self.chat_text if has_room else "",
        }
        if self.chat_tool_calls:
            msg_obj["tool_calls"] = self.chat_tool_calls
        payload: dict[str, Any] = {
            "id": "chatcmpl-fake",
            "object": "chat.completion",
            "created": 1700000000,
            "model": self.chat_model,
            "choices": [
                {
                    "index": 0,
                    "message": msg_obj,
                    "finish_reason": (
                        "length"
                        if not has_room
                        else ("tool_calls" if self.chat_tool_calls else "stop")
                    ),
                }
            ],
        }
        if self.chat_include_usage:
            completion = (5 if has_room else 0) + reasoning_used
            payload["usage"] = {
                "prompt_tokens": 12,
                "completion_tokens": completion,
                "total_tokens": 12 + completion,
            }
            if reasoning_used:
                payload["usage"]["completion_tokens_details"] = {"reasoning_tokens": reasoning_used}
        return httpx.Response(200, json=payload)

    def _handle_embeddings(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        status = self._pop_status(self.embed_status, self._embed_calls)
        self._embed_calls += 1
        err = self._maybe_error(request, status, self.embed_error_body)
        if err is not None:
            return err

        raw_input = body.get("input", [])
        inputs = [raw_input] if isinstance(raw_input, str) else list(raw_input)
        has_dimensions = "dimensions" in body
        if has_dimensions and self.embed_mode in (
            "reject_dimensions_return_1536",
            "reject_dimensions_return_3072",
        ):
            return httpx.Response(
                self.embed_reject_status,
                json={"error": {"message": "Unknown parameter: 'dimensions'"}},
            )

        if self.embed_mode == "support_dimensions":
            dim = (
                int(body["dimensions"]) if has_dimensions else self.embed_default_dim_without_param
            )
        elif self.embed_mode == "reject_dimensions_return_1536":
            dim = 1536
        else:
            dim = 3072

        data = [
            {"object": "embedding", "index": idx, "embedding": [0.01] * dim}
            for idx, _ in enumerate(inputs)
        ]
        return httpx.Response(
            200,
            json={
                "object": "list",
                "model": self.embed_model,
                "data": data,
                "usage": {
                    "prompt_tokens": max(1, len(inputs) * 4),
                    "total_tokens": max(1, len(inputs) * 4),
                },
            },
        )

    def handle(self, request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] | None = None
        if request.content:
            body = json.loads(request.content.decode("utf-8"))
        self.requests.append(
            RecordedRequest(
                method=request.method,
                path=request.url.path,
                headers=dict(request.headers),
                body=body,
            )
        )
        path = request.url.path.rstrip("/")
        if request.method == "GET" and path.endswith("/models"):
            return self._handle_models(request)
        if request.method == "POST" and path.endswith("/chat/completions"):
            return self._handle_chat(request, body or {})
        if request.method == "POST" and path.endswith("/embeddings"):
            return self._handle_embeddings(request, body or {})
        return httpx.Response(404, json={"error": {"message": f"Not found: {path}"}})

    def make_http_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))

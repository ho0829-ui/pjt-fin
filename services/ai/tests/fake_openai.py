"""Fake OpenAI-compatible HTTP server backed by ``httpx.MockTransport``.

Used exclusively by tests so no external network or real sockets are touched.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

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
    """Configurable OpenAI-compatible mock transport for ``AsyncOpenAI``."""

    models_status: int | Literal["connect_error", "timeout"] = 200
    chat_status: int | Literal["connect_error", "timeout"] = 200
    embed_status: int | Literal["connect_error", "timeout"] = 200

    chat_text: str = "pong"
    chat_model: str = "gpt-4o-mini"
    chat_include_usage: bool = True
    reject_max_tokens: bool = False
    bad_input_sentinel: str | None = None

    stream_chunks: list[str] = field(default_factory=lambda: ["안녕", "하세요", "!"])
    stream_include_usage: bool = True
    stream_reject_options: bool = False

    embed_model: str = "text-embedding-3-small"
    embed_mode: EmbedMode = "support_dimensions"
    embed_default_dim_without_param: int = 1536

    echo_auth_in_error: bool = False
    requests: list[RecordedRequest] = field(default_factory=list)

    def _maybe_raise_or_error(
        self,
        request: httpx.Request,
        status: int | Literal["connect_error", "timeout"],
    ) -> httpx.Response | None:
        if status == "connect_error":
            raise httpx.ConnectError("mock connection refused", request=request)
        if status == "timeout":
            raise httpx.ReadTimeout("mock read timed out", request=request)
        if status != 200:
            auth = request.headers.get("authorization", "")
            msg = f"upstream error {status}"
            if self.echo_auth_in_error and auth:
                msg = f"{msg} (echoed auth: {auth})"
            return httpx.Response(
                status_code=status,
                json={"error": {"message": msg, "type": "server_error"}},
            )
        return None

    def _handle_models(self, request: httpx.Request) -> httpx.Response:
        err = self._maybe_raise_or_error(request, self.models_status)
        if err is not None:
            return err
        return httpx.Response(
            200,
            json={
                "object": "list",
                "data": [
                    {
                        "id": self.chat_model,
                        "object": "model",
                        "created": 1700000000,
                        "owned_by": "gms",
                    }
                ],
            },
        )

    def _handle_chat(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        err = self._maybe_raise_or_error(request, self.chat_status)
        if err is not None:
            return err

        if self.reject_max_tokens and "max_tokens" in body:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": (
                            "Unsupported parameter: 'max_tokens'. "
                            "Use 'max_completion_tokens' instead."
                        ),
                        "type": "invalid_request_error",
                        "param": "max_tokens",
                    }
                },
            )

        if self.bad_input_sentinel is not None:
            messages = body.get("messages", [])
            if any(
                isinstance(m, dict) and m.get("content") == self.bad_input_sentinel
                for m in messages
            ):
                return httpx.Response(
                    400,
                    json={
                        "error": {
                            "message": "input too long",
                            "type": "invalid_request_error",
                        }
                    },
                )

        if body.get("stream"):
            if self.stream_reject_options and "stream_options" in body:
                return httpx.Response(
                    400,
                    json={
                        "error": {
                            "message": "Unknown parameter: 'stream_options'",
                            "type": "invalid_request_error",
                        }
                    },
                )
            lines: list[str] = []
            for idx, piece in enumerate(self.stream_chunks):
                chunk_payload = {
                    "id": "chatcmpl-fake-stream",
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
                lines.append(f"data: {json.dumps(chunk_payload, ensure_ascii=False)}\n\n")

            final_chunk: dict[str, Any] = {
                "id": "chatcmpl-fake-stream",
                "object": "chat.completion.chunk",
                "created": 1700000000,
                "model": self.chat_model,
                "choices": [
                    {
                        "index": 0,
                        "delta": {},
                        "finish_reason": "stop",
                    }
                ],
            }
            if self.stream_include_usage and body.get("stream_options", {}).get("include_usage"):
                final_chunk["usage"] = {
                    "prompt_tokens": 11,
                    "completion_tokens": 7,
                    "total_tokens": 18,
                }
            lines.append(f"data: {json.dumps(final_chunk, ensure_ascii=False)}\n\n")
            lines.append("data: [DONE]\n\n")
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream; charset=utf-8"},
                content="".join(lines).encode("utf-8"),
            )

        payload: dict[str, Any] = {
            "id": "chatcmpl-fake",
            "object": "chat.completion",
            "created": 1700000000,
            "model": self.chat_model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": self.chat_text},
                    "finish_reason": "stop",
                }
            ],
        }
        if self.chat_include_usage:
            payload["usage"] = {
                "prompt_tokens": 12,
                "completion_tokens": 5,
                "total_tokens": 17,
            }
        return httpx.Response(200, json=payload)

    def _handle_embeddings(self, request: httpx.Request, body: dict[str, Any]) -> httpx.Response:
        err = self._maybe_raise_or_error(request, self.embed_status)
        if err is not None:
            return err

        raw_input = body.get("input", [])
        inputs = [raw_input] if isinstance(raw_input, str) else list(raw_input)
        if self.bad_input_sentinel is not None and self.bad_input_sentinel in inputs:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": "input too long",
                        "type": "invalid_request_error",
                    }
                },
            )

        has_dimensions = "dimensions" in body
        if has_dimensions and self.embed_mode in (
            "reject_dimensions_return_1536",
            "reject_dimensions_return_3072",
        ):
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": "Unknown parameter: 'dimensions'",
                        "type": "invalid_request_error",
                    }
                },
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
            {
                "object": "embedding",
                "index": idx,
                "embedding": [0.01] * dim,
            }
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

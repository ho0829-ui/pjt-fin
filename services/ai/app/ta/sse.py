"""Server-Sent Events encoding and a streaming response that always cleans up.

Events (docs/openapi/ai.yaml ``/ai/v1/ta/chat``): ``meta`` → ``token``… → ``sources`` →
``done``, or a single ``error`` that ends the stream.

:class:`SSEResponse` watches for ``http.disconnect`` whatever the server's ASGI spec
version, and always ``aclose()``s the body iterator: when the client goes away while the
generator is parked at a ``yield`` (waiting for ``send``), cancelling the send alone would
leave the generator — and the LLM stream inside it — open until garbage collection.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping
from functools import partial
from typing import Any

import anyio
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

SSE_MEDIA_TYPE = "text/event-stream"
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
CLEANUP_TIMEOUT_SEC = 5.0


def sse_event(event: str, data: Any) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


class SSEResponse(StreamingResponse):
    def __init__(
        self,
        content: AsyncIterator[str],
        *,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(
            content,
            status_code=200,
            headers={**SSE_HEADERS, **(headers or {})},
            media_type=SSE_MEDIA_TYPE,
        )
        self._content = content

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            async with anyio.create_task_group() as task_group:

                async def run_then_stop(func: Any) -> None:
                    try:
                        await func()
                    except OSError:
                        pass  # client gone while sending (ASGI spec ≥ 2.4 servers)
                    task_group.cancel_scope.cancel()

                task_group.start_soon(run_then_stop, partial(self.stream_response, send))
                await run_then_stop(partial(self.listen_for_disconnect, receive))
        finally:
            with anyio.move_on_after(CLEANUP_TIMEOUT_SEC, shield=True):
                aclose = getattr(self._content, "aclose", None)
                if aclose is not None:
                    await aclose()

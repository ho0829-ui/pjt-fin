"""Shared WebSocket inbound frame validation, JSON encoding, and token bucket (04-api.md §3)."""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from typing import Any

from apps.common.ws.codes import CLOSE_BAD_MESSAGE, CLOSE_MESSAGE_TOO_BIG

MAX_INBOUND_BYTES = 1024
RATE_BURST = 10.0
RATE_REFILL_PER_SEC = 2.0
IDLE_TIMEOUT_SEC = 75.0


class WsProtocolError(Exception):
    """Protocol violation mapped directly to a WebSocket close code and reason."""

    def __init__(self, code: int, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


def _reject_non_finite(token: str) -> Any:
    raise ValueError(f"non-finite JSON constant: {token}")


def decode_text_frame(
    text_data: str | None,
    bytes_data: bytes | None,
    *,
    max_bytes: int = MAX_INBOUND_BYTES,
) -> str:
    """Validate inbound frame is UTF-8 text within max_bytes (4400 binary, 1009 oversized)."""
    if bytes_data is not None or text_data is None:
        raise WsProtocolError(CLOSE_BAD_MESSAGE, "bad_message")
    if len(text_data) > max_bytes or len(text_data.encode("utf-8")) > max_bytes:
        raise WsProtocolError(CLOSE_MESSAGE_TOO_BIG, "message_too_big")
    return text_data


def parse_json_message(text: str, allowed_types: frozenset[str]) -> dict[str, Any]:
    """Parse JSON object with an allowed string `type` field (else 4400)."""
    try:
        payload = json.loads(text, parse_constant=_reject_non_finite)
    except (ValueError, RecursionError) as exc:
        raise WsProtocolError(CLOSE_BAD_MESSAGE, "bad_message") from exc

    if not isinstance(payload, dict):
        raise WsProtocolError(CLOSE_BAD_MESSAGE, "bad_message")

    msg_type = payload.get("type")
    if not isinstance(msg_type, str) or msg_type not in allowed_types:
        raise WsProtocolError(CLOSE_BAD_MESSAGE, "bad_message")
    return payload


def encode_json_message(payload: dict[str, Any]) -> str:
    """Serialize outgoing flat JSON message, rejecting NaN/Inf floats."""
    for value in payload.values():
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("non-finite float in websocket message")
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class TokenBucket:
    """Per-connection token bucket (burst 10, refill 2/sec by default)."""

    def __init__(
        self,
        burst: float = RATE_BURST,
        refill_per_sec: float = RATE_REFILL_PER_SEC,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._burst = burst
        self._refill = refill_per_sec
        self._clock = clock
        self._tokens = burst
        self._last = clock()

    def allow(self) -> bool:
        now = self._clock()
        elapsed = max(0.0, now - self._last)
        self._tokens = min(self._burst, self._tokens + elapsed * self._refill)
        self._last = now
        if self._tokens < 1.0:
            return False
        self._tokens -= 1.0
        return True

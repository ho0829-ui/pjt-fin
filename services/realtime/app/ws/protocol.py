"""Inbound frame checks and the flat message format ``{"type": ..., ...fields}`` (04-api §3)."""

import json
import math
from typing import Any

from starlette.types import Message

from app.ws.codes import BAD_MESSAGE, MESSAGE_TOO_BIG, Close


class ProtocolError(Exception):
    """The client broke the protocol; the connection is closed with ``close``."""

    def __init__(self, close: Close, detail: str) -> None:
        super().__init__(detail)
        self.close = close


def _reject_constant(value: str) -> Any:
    raise ValueError(f"non-finite number {value}")


def frame_text(message: Message, *, max_bytes: int) -> str:
    """Text of a ``websocket.receive`` message. Binary frames and oversize text are errors."""
    text = message.get("text")
    if text is None:
        raise ProtocolError(BAD_MESSAGE, "binary frame")
    # UTF-8 is at least one byte per character, so a long string fails before encoding
    if len(text) > max_bytes or (
        len(text) * 4 > max_bytes and len(text.encode("utf-8")) > max_bytes
    ):
        raise ProtocolError(MESSAGE_TOO_BIG, "message too big")
    return text


def parse_message(text: str, allowed_types: frozenset[str]) -> dict[str, Any]:
    """A JSON object whose ``type`` is allowed on this route; extra fields are ignored."""
    try:
        data = json.loads(text, parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        raise ProtocolError(BAD_MESSAGE, "invalid json") from exc
    if not isinstance(data, dict):
        raise ProtocolError(BAD_MESSAGE, "not an object")
    msg_type = data.get("type")
    if not isinstance(msg_type, str) or msg_type not in allowed_types:
        raise ProtocolError(BAD_MESSAGE, "type not allowed")
    return data


def encode_message(msg_type: str, **fields: Any) -> str:
    """Server -> client message text (flat: ``type`` next to the payload fields)."""
    for value in fields.values():
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("non-finite number in message")
    return json.dumps({"type": msg_type, **fields}, ensure_ascii=False, separators=(",", ":"))

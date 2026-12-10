"""WebSocket close codes (docs/spec/04-api.md §3 "닫기 코드").

4xxx codes mirror the HTTP status with the same meaning. Handshake rejections happen
before ``accept`` and reach a browser as 1006: Origin -> HTTP 403, draining -> HTTP 503.
"""

from dataclasses import dataclass
from enum import IntEnum


class CloseCode(IntEnum):
    NORMAL = 1000
    MESSAGE_TOO_BIG = 1009
    INTERNAL_ERROR = 1011
    SERVER_RESTART = 1012
    BAD_MESSAGE = 4400
    UNAUTHORIZED = 4401  # reserved for golden bell tickets (F-GB)
    FORBIDDEN = 4403  # reserved (F-GB)
    IDLE_TIMEOUT = 4408
    RATE_LIMITED = 4429
    SLOW_CONSUMER = 4503


@dataclass(frozen=True)
class Close:
    code: int
    reason: str


MESSAGE_TOO_BIG = Close(CloseCode.MESSAGE_TOO_BIG, "message_too_big")
INTERNAL_ERROR = Close(CloseCode.INTERNAL_ERROR, "internal_error")
SERVER_RESTART = Close(CloseCode.SERVER_RESTART, "server_restart")
BAD_MESSAGE = Close(CloseCode.BAD_MESSAGE, "bad_message")
IDLE_TIMEOUT = Close(CloseCode.IDLE_TIMEOUT, "idle_timeout")
RATE_LIMITED = Close(CloseCode.RATE_LIMITED, "rate_limited")
TOO_MANY_CONNECTIONS = Close(CloseCode.RATE_LIMITED, "too_many_connections")
SLOW_CONSUMER = Close(CloseCode.SLOW_CONSUMER, "slow_consumer")

"""WebSocket close codes and canonical reasons (04-api.md §3, D42, D60)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class CloseCode(IntEnum):
    NORMAL = 1000
    MESSAGE_TOO_BIG = 1009
    INTERNAL_ERROR = 1011
    SERVER_RESTART = 1012
    BAD_MESSAGE = 4400
    INVALID_TICKET = 4401
    FORBIDDEN = 4403
    IDLE_TIMEOUT = 4408
    RATE_LIMITED = 4429
    SLOW_CONSUMER = 4503


# Flat integer aliases (kept compatible with existing apps.goldenbell.messages imports)
CLOSE_NORMAL = int(CloseCode.NORMAL)
CLOSE_MESSAGE_TOO_BIG = int(CloseCode.MESSAGE_TOO_BIG)
CLOSE_INTERNAL_ERROR = int(CloseCode.INTERNAL_ERROR)
CLOSE_SERVER_RESTART = int(CloseCode.SERVER_RESTART)
CLOSE_BAD_MESSAGE = int(CloseCode.BAD_MESSAGE)
CLOSE_INVALID_TICKET = int(CloseCode.INVALID_TICKET)
CLOSE_FORBIDDEN = int(CloseCode.FORBIDDEN)
CLOSE_IDLE_TIMEOUT = int(CloseCode.IDLE_TIMEOUT)
CLOSE_RATE_LIMITED = int(CloseCode.RATE_LIMITED)
CLOSE_SLOW_CONSUMER = int(CloseCode.SLOW_CONSUMER)

# RFC 6455 valid close codes that a server may send on the wire
_RFC6455_1XXX_VALID = frozenset(
    {1000, 1001, 1002, 1003, 1007, 1008, 1009, 1010, 1011, 1012, 1013, 1014}
)


def is_valid_server_close_code(code: int) -> bool:
    return code in _RFC6455_1XXX_VALID or (3000 <= code <= 4999)


@dataclass(frozen=True)
class Close:
    code: int
    reason: str


EVENT_ENDED = Close(CLOSE_NORMAL, "event_ended")
MESSAGE_TOO_BIG = Close(CLOSE_MESSAGE_TOO_BIG, "message_too_big")
INTERNAL_ERROR = Close(CLOSE_INTERNAL_ERROR, "internal_error")
SERVER_RESTART = Close(CLOSE_SERVER_RESTART, "server_restart")
BAD_MESSAGE = Close(CLOSE_BAD_MESSAGE, "bad_message")
INVALID_TICKET = Close(CLOSE_INVALID_TICKET, "invalid_ticket")
FORBIDDEN = Close(CLOSE_FORBIDDEN, "forbidden")
IDLE_TIMEOUT = Close(CLOSE_IDLE_TIMEOUT, "idle_timeout")
RATE_LIMITED = Close(CLOSE_RATE_LIMITED, "rate_limited")
TOO_MANY_CONNECTIONS = Close(CLOSE_RATE_LIMITED, "too_many_connections")
SLOW_CONSUMER = Close(CLOSE_SLOW_CONSUMER, "slow_consumer")

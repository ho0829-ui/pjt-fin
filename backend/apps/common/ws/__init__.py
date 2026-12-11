"""Shared WebSocket infrastructure for F-RT (campus presence) and F-GB (golden bell).

Submodule imports are resolved lazily via PEP 562 ``__getattr__`` so importing lightweight
helpers such as ``apps.common.ws.state`` does not pull in Channels or Twisted.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "SlowConsumerDetector": ("apps.common.ws.backpressure", "SlowConsumerDetector"),
    "SlowConsumerProducer": ("apps.common.ws.backpressure", "SlowConsumerProducer"),
    "GuardedWebsocketConsumer": ("apps.common.ws.base", "GuardedWebsocketConsumer"),
    "client_ip_from_scope": ("apps.common.ws.base", "client_ip_from_scope"),
    "BAD_MESSAGE": ("apps.common.ws.codes", "BAD_MESSAGE"),
    "CLOSE_BAD_MESSAGE": ("apps.common.ws.codes", "CLOSE_BAD_MESSAGE"),
    "CLOSE_FORBIDDEN": ("apps.common.ws.codes", "CLOSE_FORBIDDEN"),
    "CLOSE_IDLE_TIMEOUT": ("apps.common.ws.codes", "CLOSE_IDLE_TIMEOUT"),
    "CLOSE_INTERNAL_ERROR": ("apps.common.ws.codes", "CLOSE_INTERNAL_ERROR"),
    "CLOSE_MESSAGE_TOO_BIG": ("apps.common.ws.codes", "CLOSE_MESSAGE_TOO_BIG"),
    "CLOSE_NORMAL": ("apps.common.ws.codes", "CLOSE_NORMAL"),
    "CLOSE_RATE_LIMITED": ("apps.common.ws.codes", "CLOSE_RATE_LIMITED"),
    "CLOSE_SERVER_RESTART": ("apps.common.ws.codes", "CLOSE_SERVER_RESTART"),
    "CLOSE_SLOW_CONSUMER": ("apps.common.ws.codes", "CLOSE_SLOW_CONSUMER"),
    "EVENT_ENDED": ("apps.common.ws.codes", "EVENT_ENDED"),
    "FORBIDDEN": ("apps.common.ws.codes", "FORBIDDEN"),
    "IDLE_TIMEOUT": ("apps.common.ws.codes", "IDLE_TIMEOUT"),
    "INTERNAL_ERROR": ("apps.common.ws.codes", "INTERNAL_ERROR"),
    "INVALID_TICKET": ("apps.common.ws.codes", "INVALID_TICKET"),
    "MESSAGE_TOO_BIG": ("apps.common.ws.codes", "MESSAGE_TOO_BIG"),
    "RATE_LIMITED": ("apps.common.ws.codes", "RATE_LIMITED"),
    "SERVER_RESTART": ("apps.common.ws.codes", "SERVER_RESTART"),
    "SLOW_CONSUMER": ("apps.common.ws.codes", "SLOW_CONSUMER"),
    "TOO_MANY_CONNECTIONS": ("apps.common.ws.codes", "TOO_MANY_CONNECTIONS"),
    "Close": ("apps.common.ws.codes", "Close"),
    "CloseCode": ("apps.common.ws.codes", "CloseCode"),
    "is_valid_server_close_code": ("apps.common.ws.codes", "is_valid_server_close_code"),
    "IDLE_TIMEOUT_SEC": ("apps.common.ws.protocol", "IDLE_TIMEOUT_SEC"),
    "MAX_INBOUND_BYTES": ("apps.common.ws.protocol", "MAX_INBOUND_BYTES"),
    "RATE_BURST": ("apps.common.ws.protocol", "RATE_BURST"),
    "RATE_REFILL_PER_SEC": ("apps.common.ws.protocol", "RATE_REFILL_PER_SEC"),
    "TokenBucket": ("apps.common.ws.protocol", "TokenBucket"),
    "WsProtocolError": ("apps.common.ws.protocol", "WsProtocolError"),
    "decode_text_frame": ("apps.common.ws.protocol", "decode_text_frame"),
    "encode_json_message": ("apps.common.ws.protocol", "encode_json_message"),
    "parse_json_message": ("apps.common.ws.protocol", "parse_json_message"),
    "RealtimeRuntime": ("apps.common.ws.runtime", "RealtimeRuntime"),
    "new_instance_id": ("apps.common.ws.runtime", "new_instance_id"),
    "ws_runtime": ("apps.common.ws.runtime", "ws_runtime"),
    "is_draining": ("apps.common.ws.state", "is_draining"),
    "set_draining": ("apps.common.ws.state", "set_draining"),
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    module = import_module(module_name)
    return getattr(module, attr_name)

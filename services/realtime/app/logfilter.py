"""Drop uvicorn's per-connection WebSocket lines.

uvicorn logs every handshake as ``<client ip:port> - "WebSocket <path>" [accepted]`` and the
websockets library adds "connection open"/"connection closed", all at INFO on
``uvicorn.error``. Client addresses must not reach the logs, and one line per connection is
noise at thousands of connections; the counters in ``RealtimeStats`` replace them.
"""

import logging

_UVICORN_WS_PREFIX = '%s - "WebSocket '
_WEBSOCKETS_LINES = frozenset({"connection open", "connection closed"})


class WebSocketConnectionLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.msg
        if not isinstance(msg, str):
            return True
        return not (msg.startswith(_UVICORN_WS_PREFIX) or msg in _WEBSOCKETS_LINES)


def install_ws_log_filter() -> None:
    logger = logging.getLogger("uvicorn.error")
    if not any(isinstance(f, WebSocketConnectionLogFilter) for f in logger.filters):
        logger.addFilter(WebSocketConnectionLogFilter())

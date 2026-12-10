"""Drop uvicorn's per-connection WebSocket lines.

uvicorn logs every handshake as ``<client ip:port> - "WebSocket <path>" [accepted]`` and the
websockets library adds "connection open"/"connection closed" and, for a refused handshake
(bad Origin, draining, IP limit), "connection rejected (403 Forbidden)", all at INFO on
``uvicorn.error``. Client addresses must not reach the logs, and one line per connection is
noise at thousands of connections; the counters in ``RealtimeStats`` (``stats.rejected``
for refusals) replace them.
"""

import logging

_UVICORN_WS_PREFIX = '%s - "WebSocket '
_WEBSOCKETS_LINES = frozenset({"connection open", "connection closed"})
_WEBSOCKETS_REJECTED_PREFIX = "connection rejected ("  # "connection rejected (%d %s)"


class WebSocketConnectionLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.msg
        if not isinstance(msg, str):
            return True
        return not (
            msg.startswith((_UVICORN_WS_PREFIX, _WEBSOCKETS_REJECTED_PREFIX))
            or msg in _WEBSOCKETS_LINES
        )


def install_ws_log_filter() -> None:
    logger = logging.getLogger("uvicorn.error")
    if not any(isinstance(f, WebSocketConnectionLogFilter) for f in logger.filters):
        logger.addFilter(WebSocketConnectionLogFilter())

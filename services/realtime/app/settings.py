"""Realtime service constants (F-RT, docs/spec/04-api.md §3).

Only ``RT_MAX_CONNECTIONS_PER_IP`` comes from the environment (campus_common.config); every
other value is a service constant. Tests pass shorter timings through ``RealtimeConfig``.
"""

from dataclasses import dataclass
from urllib.parse import urlsplit

from campus_common.config import Settings
from campus_common.redis import PRESENCE_INST_TTL_SEC

# 1-second batching for campus presence (services/realtime/CLAUDE.md)
TICK_SEC = 1.0
# A server's presence counts only while it refreshed within this window (= key TTL, D34)
PRESENCE_WINDOW_MS = PRESENCE_INST_TTL_SEC * 1000
# Client sends {"type": "ping"} every 25s; 75s = three missed pings, and still above the
# 1-per-minute timer floor browsers apply to background tabs
CLIENT_PING_INTERVAL_SEC = 25.0
IDLE_TIMEOUT_SEC = 75.0
# Largest inbound text message the app accepts (uvicorn --ws-max-size 4096 bounds the frame)
MAX_MESSAGE_BYTES = 1024
# Per-connection outbound queue; a full queue or a stuck send means a slow client
SEND_QUEUE_SIZE = 32
SEND_TIMEOUT_SEC = 5.0
# Waiting for the close handshake we start ourselves
CLOSE_TIMEOUT_SEC = 2.0
# Inbound message budget per connection (token bucket)
RATE_CAPACITY = 10.0
RATE_REFILL_PER_SEC = 2.0
# Drain on SIGTERM: close existing connections spread over this window, then wait at most
DRAIN_SPREAD_SEC = 2.0
DRAIN_TIMEOUT_SEC = 8.0
# building_slug allowlist refresh (DB ``buildings``)
SLUG_REFRESH_SEC = 60.0
SLUG_LOAD_TIMEOUT_SEC = 5.0
# Periodic INFO summary (connection counts only)
SUMMARY_EVERY_SEC = 60.0


_DEFAULT_PORTS = {"http": 80, "https": 443}


def origin_of(url: str) -> str | None:
    """``scheme://host[:port]`` in lower case without the scheme's default port (so
    ``DOMAIN=https://campus.example:443`` matches a browser's ``https://campus.example``),
    or None for anything that is not an absolute URL with a host.

    Path, query and fragment are dropped (``DOMAIN`` may carry a path); userinfo is too, so
    callers checking an ``Origin`` header must refuse those parts first (``origin_allowed``).
    """
    try:
        parts = urlsplit(url.strip())  # ValueError: unbalanced IPv6 brackets ("https://[::1")
        port = parts.port  # ValueError: not a number or out of range
    except ValueError:
        return None
    if not parts.scheme or not parts.netloc:
        return None
    host = parts.hostname  # lower case, without userinfo and IPv6 brackets
    if not host:
        return None
    if ":" in host:
        host = f"[{host}]"
    scheme = parts.scheme.lower()
    if port is None or port == _DEFAULT_PORTS.get(scheme):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


@dataclass(frozen=True)
class RealtimeConfig:
    allowed_origin: str
    max_connections_per_ip: int = 200  # per server; 0 = unlimited
    tick_sec: float = TICK_SEC
    presence_window_ms: int = PRESENCE_WINDOW_MS
    idle_timeout_sec: float = IDLE_TIMEOUT_SEC
    max_message_bytes: int = MAX_MESSAGE_BYTES
    send_queue_size: int = SEND_QUEUE_SIZE
    send_timeout_sec: float = SEND_TIMEOUT_SEC
    close_timeout_sec: float = CLOSE_TIMEOUT_SEC
    rate_capacity: float = RATE_CAPACITY
    rate_refill_per_sec: float = RATE_REFILL_PER_SEC
    drain_spread_sec: float = DRAIN_SPREAD_SEC
    drain_timeout_sec: float = DRAIN_TIMEOUT_SEC
    slug_refresh_sec: float = SLUG_REFRESH_SEC
    slug_load_timeout_sec: float = SLUG_LOAD_TIMEOUT_SEC
    summary_every_sec: float = SUMMARY_EVERY_SEC

    @classmethod
    def from_settings(cls, settings: Settings) -> "RealtimeConfig":
        origin = origin_of(settings.domain)
        if origin is None:
            raise RuntimeError("DOMAIN must be an absolute URL")
        return cls(
            allowed_origin=origin,
            max_connections_per_ip=settings.rt_max_connections_per_ip,
        )

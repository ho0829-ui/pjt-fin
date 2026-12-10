"""Plain counters, kept so F-CTRL can export them to Prometheus without touching call sites."""

from collections import Counter
from dataclasses import dataclass, field


@dataclass
class RealtimeStats:
    accepted: Counter[str] = field(default_factory=Counter)  # by route
    rejected: Counter[str] = field(default_factory=Counter)  # by reason (draining, origin, ...)
    closed: Counter[str] = field(default_factory=Counter)  # by close reason (or "peer")
    messages_in: Counter[str] = field(default_factory=Counter)  # by message type
    messages_out: int = 0
    send_overflow: int = 0

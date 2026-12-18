"""Lightweight process-wide draining flag (zero Django/Channels/Twisted imports)."""

from __future__ import annotations

_draining: bool = False


def is_draining() -> bool:
    """Return True while this ASGI process is draining before shutdown."""
    return _draining


def set_draining(value: bool) -> None:
    """Update the process-wide draining flag."""
    global _draining
    _draining = bool(value)

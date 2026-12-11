from __future__ import annotations

import ipaddress
from typing import Any

from django.conf import settings

UNKNOWN_CLIENT_IP = "unknown"


def _normalize_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def resolve_client_ip(
    forwarded_for: list[str],
    peer_host: str | None,
    trusted_hops: int,
) -> str:
    """Resolve the N-th X-Forwarded-For entry from the right, falling back to peer_host."""
    if trusted_hops > 0:
        entries = [part.strip() for raw in forwarded_for for part in raw.split(",")]
        entries = [entry for entry in entries if entry]
        if len(entries) >= trusted_hops:
            candidate = _normalize_ip(entries[-trusted_hops])
            if candidate is not None:
                return candidate
    if peer_host:
        return _normalize_ip(peer_host) or peer_host
    return UNKNOWN_CLIENT_IP


def get_client_ip(request: Any) -> str:
    """Extract client IP honoring TRUSTED_PROXY_HOPS."""
    meta = getattr(request, "META", {}) or {}
    raw_xff = meta.get("HTTP_X_FORWARDED_FOR")
    forwarded_for = [raw_xff] if isinstance(raw_xff, str) and raw_xff else []
    peer_host = meta.get("REMOTE_ADDR")
    trusted_hops = int(getattr(settings, "TRUSTED_PROXY_HOPS", 0))
    return resolve_client_ip(
        forwarded_for,
        peer_host if isinstance(peer_host, str) else None,
        trusted_hops,
    )

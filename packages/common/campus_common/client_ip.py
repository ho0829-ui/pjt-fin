"""Client IP resolution behind trusted reverse proxies.

``TRUSTED_PROXY_HOPS`` = number of proxies we operate that each append one entry to
``X-Forwarded-For``. The client IP is the N-th entry from the right; anything further
left can be forged by the client and is ignored.

- local (Vite proxy / direct): 0 -> socket peer address
- prod (CloudFront -> ALB -> task): 2 -> CloudFront appends the viewer IP, ALB appends the
  CloudFront edge IP. Only safe while the ALB accepts traffic from CloudFront alone.
"""

import ipaddress

from starlette.requests import HTTPConnection

from campus_common.config import get_settings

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
    """Pure resolver: N-th X-Forwarded-For entry from the right, else the socket peer."""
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


def get_client_ip(conn: HTTPConnection) -> str:
    """Client IP for rate limiting and audit, honoring ``TRUSTED_PROXY_HOPS``."""
    return resolve_client_ip(
        conn.headers.getlist("x-forwarded-for"),
        conn.client.host if conn.client else None,
        get_settings().trusted_proxy_hops,
    )

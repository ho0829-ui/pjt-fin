"""Shared Redis public GET response cache (D54, D62).

Used by the 9 non-personalized public GET allow-list endpoints (F-MAP, F-LAB, F-LIB)
and invalidated on content sync (F-TA) or bypassed via control-room toggle (F-CTRL).

Rules:
- Uses ``apps.common.redis.get_redis()`` + ``rkey("cache", scope, hash)`` directly
  (never Django's ``CACHES`` / ``django_redis``) so ``REDIS_KEY_PREFIX`` isolates
  test runs and tests execute the exact same Redis path as production.
- Stores 2xx DRF ``Response`` payloads only; non-2xx responses and exceptions are
  never cached. Only ``status`` and ``data`` are stored: response headers set by the
  builder (e.g. ``Retry-After``) are not replayed on a hit, so views that need
  per-response headers must not use this cache.
- NEVER use this cache for authenticated, user-specific, or personalized responses.
  Only non-personalized public GET views (the D54 9 allow-list endpoints) may opt in.
- If ``rkey("control", "cache_off")`` exists in Redis, both cache reads and writes
  are bypassed regardless of ``CONTROL_ROOM_DEMO`` (F-CTRL enforces demo-only writes).
- On Redis failure, logs once per state transition and returns ``builder()`` directly.
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import re
from collections.abc import Callable, Mapping
from threading import Lock
from typing import Any
from urllib.parse import urlencode

from django.conf import settings
from redis.exceptions import RedisError
from rest_framework.response import Response
from rest_framework.utils.encoders import JSONEncoder as DRFJSONEncoder

from apps.common.redis import delete_by_prefix, get_redis, rkey
from apps.common.renderers import Envelope

logger = logging.getLogger(__name__)

DEFAULT_PUBLIC_CACHE_TTL_SEC = 60
_SCOPE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")

_state_lock = Lock()
_redis_failing = False


def _validate_scope(scope: str) -> str:
    if not isinstance(scope, str) or _SCOPE_PATTERN.fullmatch(scope) is None:
        raise ValueError(
            "cache scope must match ^[a-z0-9][a-z0-9_.-]{0,63}$ (no colons or glob characters)."
        )
    return scope


def _resolve_ttl(ttl: int | None) -> int:
    if ttl is None:
        resolved = int(getattr(settings, "PUBLIC_CACHE_TTL_SEC", DEFAULT_PUBLIC_CACHE_TTL_SEC))
    else:
        if isinstance(ttl, bool) or not isinstance(ttl, int):
            raise ValueError("cache ttl must be an integer number of seconds.")
        resolved = ttl
    if resolved < 1:
        raise ValueError("cache ttl must be at least 1 second.")
    return resolved


def _mark_redis_failed(exc: Exception) -> None:
    global _redis_failing
    with _state_lock:
        if not _redis_failing:
            _redis_failing = True
            logger.warning(
                "public response cache redis unavailable (%s); bypassing cache",
                type(exc).__name__,
            )


def _mark_redis_recovered() -> None:
    global _redis_failing
    with _state_lock:
        if _redis_failing:
            _redis_failing = False
            logger.info("public response cache redis recovered")


def reset_cache_state_for_tests() -> None:
    """Reset Redis outage log-dedup state between tests."""
    global _redis_failing
    with _state_lock:
        _redis_failing = False


def cache_off_key() -> str:
    """Return the prefixed Redis bypass flag key written by F-CTRL."""
    return rkey("control", "cache_off")


def _extract_query_pairs(request: Any) -> list[tuple[str, str]]:
    params = getattr(request, "query_params", None)
    if params is None:
        params = getattr(request, "GET", None)
    if params is None:
        return []
    if hasattr(params, "lists"):
        pairs = [(str(k), str(v)) for k, vals in params.lists() for v in vals]
    elif isinstance(params, Mapping):
        pairs = [(str(k), str(v)) for k, v in params.items()]
    else:
        return []
    pairs.sort()
    return pairs


def build_cache_key(request: Any, scope: str) -> str:
    """Build a deterministic Redis key ``{prefix}cache:{scope}:{sha256}`` for a request."""
    valid_scope = _validate_scope(scope)
    path = str(getattr(request, "path", ""))
    canonical_query = urlencode(_extract_query_pairs(request))
    canonical = f"{path}?{canonical_query}"
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return rkey("cache", valid_scope, digest)


def _deserialize_response(raw: str) -> Response | None:
    try:
        entry = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(entry, dict):
        return None
    status_code = entry.get("status")
    is_envelope = entry.get("envelope")
    if (
        not isinstance(status_code, int)
        or isinstance(status_code, bool)
        or not (200 <= status_code < 300)
        or not isinstance(is_envelope, bool)
        or "data" not in entry
    ):
        return None
    payload = entry["data"]
    if is_envelope:
        if not isinstance(payload, dict):
            return None
        return Response(Envelope(payload), status=status_code)
    return Response(payload, status=status_code)


def _serialize_response(response: Response) -> str:
    is_envelope = isinstance(response.data, Envelope)
    payload_data = dict(response.data) if is_envelope else response.data
    return json.dumps(
        {
            "status": int(response.status_code),
            "envelope": is_envelope,
            "data": payload_data,
        },
        cls=DRFJSONEncoder,
        separators=(",", ":"),
    )


def cached_response(
    request: Any,
    scope: str,
    builder: Callable[[], Response],
    *,
    ttl: int | None = None,
) -> Response:
    """Return a cached public GET DRF ``Response`` or invoke ``builder()`` on miss/bypass.

    Rules:
    - Only GET requests are cached; other methods invoke ``builder()`` directly.
    - Only 2xx DRF ``Response`` objects are stored.
    - Never use for authenticated or user-specific responses (public GET allow-list only).
    - Bypasses both read and write whenever ``rkey("control", "cache_off")`` exists.
    - Falls back to ``builder()`` on Redis failure without failing the request.
    """
    valid_scope = _validate_scope(scope)
    resolved_ttl = _resolve_ttl(ttl)

    if str(getattr(request, "method", "GET")).upper() != "GET":
        return builder()

    key = build_cache_key(request, valid_scope)
    try:
        client = get_redis()
        if client.exists(cache_off_key()):
            _mark_redis_recovered()
            return builder()
        cached_raw = client.get(key)
        _mark_redis_recovered()
    except (RedisError, OSError) as exc:
        _mark_redis_failed(exc)
        return builder()

    if cached_raw is not None:
        restored = _deserialize_response(cached_raw)
        if restored is not None:
            return restored

    response = builder()
    if isinstance(response, Response) and 200 <= response.status_code < 300:
        try:
            serialized = _serialize_response(response)
        except (TypeError, ValueError) as exc:
            # A cache problem must never break a valid response: serve it uncached.
            logger.warning(
                "public response cache skipped unserializable payload scope=%s (%s)",
                valid_scope,
                type(exc).__name__,
            )
            return response
        try:
            client.set(key, serialized, ex=resolved_ttl)
            _mark_redis_recovered()
        except (RedisError, OSError) as exc:
            _mark_redis_failed(exc)
    return response


def cached_public_get(
    scope: str,
    *,
    ttl: int | None = None,
) -> Callable[[Callable[..., Response]], Callable[..., Response]]:
    """Decorator for non-personalized public GET DRF view methods or functions.

    Example::

        class ConceptListView(APIView):
            @cached_public_get("labs")
            def get(self, request: Request) -> Response:
                return Response({"concepts": ...})

    Never apply this decorator to views whose response varies by authenticated user.
    """
    valid_scope = _validate_scope(scope)
    if ttl is not None:
        _resolve_ttl(ttl)

    def _decorator(func: Callable[..., Response]) -> Callable[..., Response]:
        @functools.wraps(func)
        def _wrapped(*args: Any, **kwargs: Any) -> Response:
            request: Any = None
            if args and hasattr(args[0], "method") and hasattr(args[0], "path"):
                request = args[0]
            elif len(args) >= 2 and hasattr(args[1], "method") and hasattr(args[1], "path"):
                request = args[1]
            elif "request" in kwargs:
                request = kwargs["request"]

            if request is None:
                return func(*args, **kwargs)
            return cached_response(
                request,
                valid_scope,
                lambda: func(*args, **kwargs),
                ttl=ttl,
            )

        return _wrapped

    return _decorator


def invalidate(scope: str | None = None) -> int:
    """Delete cached public GET responses under the current REDIS_KEY_PREFIX.

    - ``invalidate()`` deletes ``{prefix}cache:*``.
    - ``invalidate("labs")`` deletes ``{prefix}cache:labs:*``.
    """
    if scope is None:
        prefix = f"{rkey('cache')}:"
    else:
        prefix = f"{rkey('cache', _validate_scope(scope))}:"
    try:
        removed = delete_by_prefix(prefix)
        _mark_redis_recovered()
        return removed
    except (RedisError, OSError) as exc:
        _mark_redis_failed(exc)
        return 0

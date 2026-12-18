"""Shared Redis public GET response cache (D54, D62).

Used by the 9 non-personalized public GET allow-list endpoints (F-MAP, F-LAB, F-LIB)
and invalidated on content sync (F-TA) or bypassed via control-room toggle (F-CTRL).

Rules:
- Uses ``apps.common.redis.get_redis()`` + ``rkey("cache", scope, hash)`` directly
  (never Django's ``CACHES`` / ``django_redis``) so ``REDIS_KEY_PREFIX`` isolates
  test runs and tests execute the exact same Redis path as production.
- Only the query parameters listed in ``query_params`` go into the key. A request with
  any other parameter, an allowed parameter repeated (``?a=1&a=1``), a value longer
  than ``MAX_QUERY_VALUE_LEN`` characters, or a body larger than ``MAX_BODY_BYTES``
  bypasses the cache (builder only), so random query strings cannot create unbounded
  keys in the shared Redis. (Views read one value with ``.get()``; repeats would
  otherwise pass the view's validation and still produce a new key each time.)
- Stores 2xx DRF ``Response`` payloads only; non-2xx responses and exceptions are
  never cached. Only ``status`` and ``data`` are stored: response headers set by the
  builder (e.g. ``Retry-After``) are not replayed on a hit, so views that need
  per-response headers must not use this cache.
- NEVER use this cache for authenticated, user-specific, or personalized responses.
  A cached view declares ``authentication_classes = []`` and
  ``permission_classes = [AllowAny]``. As a safety net, responses built for an
  authenticated request (``request.user.is_authenticated``, guests included) are never
  stored; such requests may still read entries that anonymous requests stored.
- If ``rkey("control", "cache_off")`` exists in Redis, both cache reads and writes
  are bypassed regardless of ``CONTROL_ROOM_DEMO`` (F-CTRL enforces demo-only writes).
- Each lookup counts ``hit`` / ``miss`` / ``bypass`` (cache-off) for the control room
  hit rate (``apps.common.metrics``, D64).
- On Redis failure, returns ``builder()`` and skips Redis for ``REDIS_BYPASS_SEC``
  seconds (no per-request timeout while Redis is down); logs only on state changes.
- Writers (e.g. ``sync_content``) call ``invalidate()`` after the DB commit
  (``transaction.on_commit``). A build that started before the invalidation may still
  store the old value, so a change can show up to the TTL late.
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import re
import time
from collections.abc import Callable, Iterable
from threading import Lock
from typing import Any
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpRequest
from redis.exceptions import RedisError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.utils.encoders import JSONEncoder as DRFJSONEncoder

from apps.common.metrics import record_cache
from apps.common.redis import delete_by_prefix, get_redis, rkey
from apps.common.renderers import Envelope

logger = logging.getLogger(__name__)

DEFAULT_PUBLIC_CACHE_TTL_SEC = 60
# Longest query value (characters) that may be part of a cache key; longer -> bypass.
MAX_QUERY_VALUE_LEN = 128
# Largest serialized entry (bytes) that is stored; larger -> served uncached.
MAX_BODY_BYTES = 512 * 1024
# After a Redis error, skip Redis for this many seconds.
REDIS_BYPASS_SEC = 5.0

# Lowercase, must start with a letter (no colons, glob characters or digit-led scopes).
_SCOPE_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")

_monotonic = time.monotonic
_state_lock = Lock()
_redis_failing = False
_bypass_until = 0.0
_oversize_warned: set[str] = set()


def _validate_scope(scope: str) -> str:
    if not isinstance(scope, str) or _SCOPE_PATTERN.fullmatch(scope) is None:
        raise ValueError(
            "cache scope must match ^[a-z][a-z0-9_.-]{0,63}$ (no colons or glob characters)."
        )
    return scope


def _validate_query_params(query_params: Iterable[str]) -> frozenset[str]:
    if isinstance(query_params, str):
        raise ValueError("cache query_params must be a tuple of parameter names, not a string.")
    names = frozenset(query_params)
    if not all(isinstance(name, str) and name for name in names):
        raise ValueError("cache query_params must contain non-empty parameter names.")
    return names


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
    global _redis_failing, _bypass_until
    with _state_lock:
        _bypass_until = _monotonic() + REDIS_BYPASS_SEC
        if not _redis_failing:
            _redis_failing = True
            logger.warning(
                "public response cache redis unavailable (%s); bypassing cache for %.0fs",
                type(exc).__name__,
                REDIS_BYPASS_SEC,
            )


def _mark_redis_recovered() -> None:
    global _redis_failing
    with _state_lock:
        if _redis_failing:
            _redis_failing = False
            logger.info("public response cache redis recovered")


def _in_bypass_window() -> bool:
    with _state_lock:
        return _monotonic() < _bypass_until


def reset_cache_state_for_tests() -> None:
    """Reset Redis outage state (log dedup and bypass window) between tests."""
    global _redis_failing, _bypass_until
    with _state_lock:
        _redis_failing = False
        _bypass_until = 0.0
        _oversize_warned.clear()


def cache_off_key() -> str:
    """Return the prefixed Redis bypass flag key written by F-CTRL."""
    return rkey("control", "cache_off")


def _query_pairs(request: Any) -> list[tuple[str, str]]:
    params = getattr(request, "query_params", None)
    if params is None:
        params = getattr(request, "GET", None)
    if params is None:
        return []
    if hasattr(params, "lists"):
        return [(str(k), str(v)) for k, vals in params.lists() for v in vals]
    return [(str(k), str(v)) for k, v in dict(params).items()]


def build_cache_key(
    request: Any,
    scope: str,
    query_params: Iterable[str] = (),
) -> str | None:
    """Build ``{prefix}cache:{scope}:{sha256}`` for a request, or ``None`` to bypass.

    Returns ``None`` when the request carries a query parameter outside
    ``query_params``, the same parameter more than once, or a value longer than
    ``MAX_QUERY_VALUE_LEN``. Allowed parameters are sorted, so their order does not
    change the key.
    """
    valid_scope = _validate_scope(scope)
    allowed = _validate_query_params(query_params)
    pairs = _query_pairs(request)
    seen: set[str] = set()
    for name, value in pairs:
        if name not in allowed or name in seen or len(value) > MAX_QUERY_VALUE_LEN:
            return None
        seen.add(name)
    pairs.sort()
    path = str(getattr(request, "path", ""))
    canonical = f"{path}?{urlencode(pairs)}"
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
        ensure_ascii=False,
    )


def _is_authenticated(request: Request) -> bool:
    user = getattr(request, "user", None)
    return bool(getattr(user, "is_authenticated", False))


def _require_drf_request(request: Any) -> Request:
    if not isinstance(request, Request):
        raise TypeError(
            "public response cache needs a DRF Request: put @cached_public_get innermost "
            "(below @api_view / method decorators) or call cached_response() inside the view."
        )
    return request


def cached_response(
    request: Request,
    scope: str,
    builder: Callable[[], Response],
    *,
    ttl: int | None = None,
    query_params: Iterable[str] = (),
) -> Response:
    """Return a cached public GET DRF ``Response`` or invoke ``builder()`` on miss/bypass.

    Rules:
    - ``request`` must be a DRF ``Request`` (``TypeError`` otherwise).
    - Only GET requests are cached; other methods invoke ``builder()`` directly.
    - Only parameters in ``query_params`` may appear in the query string, each at most
      once; any other parameter, a repeated one, or a value over
      ``MAX_QUERY_VALUE_LEN`` bypasses the cache.
    - Only 2xx DRF ``Response`` objects up to ``MAX_BODY_BYTES`` are stored, and never
      when the request is authenticated (guests included).
    - Bypasses both read and write whenever ``rkey("control", "cache_off")`` exists.
    - Falls back to ``builder()`` on Redis failure without failing the request.
    """
    valid_scope = _validate_scope(scope)
    allowed = _validate_query_params(query_params)
    resolved_ttl = _resolve_ttl(ttl)
    _require_drf_request(request)

    if str(request.method).upper() != "GET":
        return builder()

    key = build_cache_key(request, valid_scope, allowed)
    if key is None or _in_bypass_window():
        return builder()

    try:
        client = get_redis()
        if client.exists(cache_off_key()):
            _mark_redis_recovered()
            record_cache("bypass", client)
            return builder()
        cached_raw = client.get(key)
        _mark_redis_recovered()
    except (RedisError, OSError) as exc:
        _mark_redis_failed(exc)
        return builder()

    if cached_raw is not None:
        restored = _deserialize_response(cached_raw)
        if restored is not None:
            record_cache("hit", client)
            return restored
    record_cache("miss", client)

    response = builder()
    if not (isinstance(response, Response) and 200 <= response.status_code < 300):
        return response
    if _is_authenticated(request):
        return response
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
    if len(serialized.encode("utf-8")) > MAX_BODY_BYTES:
        with _state_lock:
            first = valid_scope not in _oversize_warned
            _oversize_warned.add(valid_scope)
        if first:
            logger.warning(
                "public response cache skipped body over %d bytes scope=%s",
                MAX_BODY_BYTES,
                valid_scope,
            )
        return response
    try:
        client.set(key, serialized, ex=resolved_ttl)
        _mark_redis_recovered()
    except (RedisError, OSError) as exc:
        _mark_redis_failed(exc)
    return response


def _find_request(args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    for candidate in (*args[:2], kwargs.get("request")):
        if isinstance(candidate, (Request, HttpRequest)):
            return candidate
    return None


def cached_public_get(
    scope: str,
    *,
    ttl: int | None = None,
    query_params: Iterable[str] = (),
) -> Callable[[Callable[..., Response]], Callable[..., Response]]:
    """Decorator for non-personalized public GET DRF view methods or ``@api_view`` functions.

    Put it innermost: directly on the ``get`` method of an ``APIView``, or below
    ``@api_view`` / ``@permission_classes`` on a function view, so it receives a DRF
    ``Request`` (a Django ``HttpRequest`` raises ``TypeError``). Example::

        class ConceptListView(APIView):
            authentication_classes = []
            permission_classes = [AllowAny]

            @cached_public_get("labs", query_params=("building_slug",))
            def get(self, request: Request) -> Response:
                return Response({"concepts": ...})

    Never apply this decorator to views whose response varies by authenticated user.
    """
    valid_scope = _validate_scope(scope)
    allowed = _validate_query_params(query_params)
    if ttl is not None:
        _resolve_ttl(ttl)

    def _decorator(func: Callable[..., Response]) -> Callable[..., Response]:
        @functools.wraps(func)
        def _wrapped(*args: Any, **kwargs: Any) -> Response:
            request = _find_request(args, kwargs)
            return cached_response(
                request,
                valid_scope,
                lambda: func(*args, **kwargs),
                ttl=ttl,
                query_params=allowed,
            )

        return _wrapped

    return _decorator


def invalidate(scope: str | None = None) -> int:
    """Delete cached public GET responses under the current REDIS_KEY_PREFIX.

    - ``invalidate()`` deletes ``{prefix}cache:*``.
    - ``invalidate("labs")`` deletes ``{prefix}cache:labs:*``.

    Call it after the DB commit (``transaction.on_commit``). A request that started
    building before the call may still store the old value, so a change can be served
    up to the TTL (``PUBLIC_CACHE_TTL_SEC``) late.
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

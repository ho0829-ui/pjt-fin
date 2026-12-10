"""Redis response cache for Core's public GETs (F-CTRL step 1, D36, D44(14), D45 M10).

Cached routes (the GETs the contract marks "CDN 캐시" — 04-api.md §0·§1): the six public
reads of D36 and the two library document reads. ``/golden-bell/events*`` are public but
not marked for caching (their state changes with the host's actions), and
``/control-room/metrics`` keeps its own 5-second cache in the control room service.

- Key: ``cache:resp:{path}?{sorted query}`` (long keys hashed), TTL :data:`TTL_SEC`.
- Only ``200`` responses without ``Set-Cookie`` and with a UTF-8 body up to
  :data:`MAX_BODY_BYTES` are stored. Requests with an ``Authorization`` header are never
  read from or written to the cache.
- ``control:cache_off`` (the control room's demo switch) → the cache is neither read nor
  written and the response carries ``Cache-Control: no-store``.
- Hits and misses are counted in 10-second buckets ``cache:stats:{epoch // 10}`` (Hash
  ``hit``/``miss``, 90 s) for the control room's ``cache.hit_rate`` (a request served while
  the cache is off counts as a miss). ``X-Cache: HIT|MISS|BYPASS`` shows what happened.
- Redis unavailable → the request is served by the app as if there were no cache.

The cache switches on when the app's lifespan starts (a real server). In-process test
clients (``httpx.ASGITransport``) do not run the lifespan, so tests that share the Core
app never see each other's cached responses; cache tests turn it on explicitly.

Pure ASGI middleware, placed inside the trace-id middleware so hits still carry
``X-Trace-Id`` and an access log line. Route files are not touched.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode

from fastapi import FastAPI
from redis.exceptions import RedisError
from starlette.middleware import Middleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from campus_common.redis import cache_key, get_redis

logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"
TTL_SEC = 10
MAX_BODY_BYTES = 512 * 1024
MAX_KEY_IDENTIFIER_CHARS = 200
CACHE_OFF_KEY = "control:cache_off"
STATS_BUCKET_SEC = 10
STATS_TTL_SEC = 90
CACHE_HEADER = b"x-cache"

CACHED_ROUTES: tuple[re.Pattern[str], ...] = tuple(
    re.compile(f"^{API_PREFIX}{pattern}$")
    for pattern in (
        r"/campus/map",
        r"/buildings/[^/]+",
        r"/experiments/[^/]+",
        r"/experiments/[^/]+/questions",
        r"/concepts",
        r"/concepts/[^/]+",
        r"/library/docs",
        r"/library/docs/[^/]+",
    )
)

# Not replayed from the cache: per-request or recomputed headers.
_SKIPPED_HEADERS = frozenset(
    {
        b"content-length",
        b"x-trace-id",
        b"x-cache",
        b"date",
        b"server",
        b"x-ratelimit-remaining",
        b"retry-after",
    }
)


def is_cached_route(path: str) -> bool:
    return any(pattern.match(path) for pattern in CACHED_ROUTES)


def response_cache_key(path: str, query_string: bytes) -> str:
    query = urlencode(sorted(parse_qsl(query_string.decode("latin-1"), keep_blank_values=True)))
    identifier = f"{path}?{query}" if query else path
    if len(identifier) > MAX_KEY_IDENTIFIER_CHARS:
        identifier = "h:" + hashlib.sha256(identifier.encode("utf-8")).hexdigest()
    return cache_key("resp", identifier)


def stats_key(bucket: int) -> str:
    return f"cache:stats:{bucket}"


def stats_bucket(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STATS_BUCKET_SEC)


@dataclass
class ResponseCacheState:
    """``enabled`` is turned on by the app lifespan (see the module docstring)."""

    enabled: bool = False
    ttl_sec: int = TTL_SEC


class _WarnOnce:
    """One warning per outage: repeated Redis failures are not logged again until it works."""

    def __init__(self) -> None:
        self.failing = False

    def failed(self, what: str, exc: BaseException) -> None:
        if not self.failing:
            logger.warning(
                "response cache: %s failed (%s); serving uncached", what, type(exc).__name__
            )
        self.failing = True

    def ok(self) -> None:
        if self.failing:
            logger.info("response cache: redis recovered")
        self.failing = False


def _encode(headers: list[tuple[bytes, bytes]], body: bytes) -> str | None:
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return None
    head = json.dumps([[k.decode("latin-1"), v.decode("latin-1")] for k, v in headers])
    return f"{head}\n{text}"


def _decode(raw: str) -> tuple[list[tuple[bytes, bytes]], bytes] | None:
    head, sep, text = raw.partition("\n")
    if not sep:
        return None
    try:
        pairs = json.loads(head)
        headers = [(str(k).encode("latin-1"), str(v).encode("latin-1")) for k, v in pairs]
    except (ValueError, TypeError):
        return None
    return headers, text.encode("utf-8")


def _with_header(headers: list[tuple[bytes, bytes]], name: bytes, value: bytes) -> list[Any]:
    return [(k, v) for k, v in headers if k.lower() != name] + [(name, value)]


class ResponseCacheMiddleware:
    def __init__(self, app: ASGIApp, *, state: ResponseCacheState) -> None:
        self.app = app
        self.state = state
        self._warn = _WarnOnce()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or not self.state.enabled
            or scope.get("method") != "GET"
            or not is_cached_route(scope.get("path", ""))
        ):
            await self.app(scope, receive, send)
            return

        has_auth = any(k.lower() == b"authorization" for k, _ in scope.get("headers", ()))
        key = (
            None if has_auth else response_cache_key(scope["path"], scope.get("query_string", b""))
        )
        try:
            async with get_redis().pipeline(transaction=False) as pipe:
                pipe.exists(CACHE_OFF_KEY)
                if key is not None:
                    pipe.get(key)
                found = await pipe.execute()
        except (RedisError, OSError) as exc:
            self._warn.failed("lookup", exc)
            await self.app(scope, receive, send)
            return
        self._warn.ok()

        cache_off = bool(found[0])
        if cache_off or key is None:
            await self._bypass(scope, receive, send, no_store=cache_off)
            if cache_off and key is not None:
                await self._count("miss")
            return

        cached = _decode(found[1]) if found[1] is not None else None
        if cached is not None:
            await self._replay(send, *cached)
            await self._count("hit")
            return
        await self._miss(scope, receive, send, key)
        await self._count("miss")

    async def _bypass(self, scope: Scope, receive: Receive, send: Send, *, no_store: bool) -> None:
        async def send_bypass(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = _with_header(list(message.get("headers", ())), CACHE_HEADER, b"BYPASS")
                if no_store:
                    headers = _with_header(headers, b"cache-control", b"no-store")
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_bypass)

    async def _replay(self, send: Send, headers: list[tuple[bytes, bytes]], body: bytes) -> None:
        out = _with_header(headers, CACHE_HEADER, b"HIT")
        out.append((b"content-length", str(len(body)).encode("latin-1")))
        await send({"type": "http.response.start", "status": 200, "headers": out})
        await send({"type": "http.response.body", "body": body, "more_body": False})

    async def _miss(self, scope: Scope, receive: Receive, send: Send, key: str) -> None:
        status = 0
        stored_headers: list[tuple[bytes, bytes]] = []
        cacheable = True
        chunks: list[bytes] = []
        size = 0

        async def send_miss(message: Message) -> None:
            nonlocal status, stored_headers, cacheable, size
            if message["type"] == "http.response.start":
                status = int(message["status"])
                headers = list(message.get("headers", ()))
                if status != 200 or any(k.lower() == b"set-cookie" for k, _ in headers):
                    cacheable = False
                stored_headers = [(k, v) for k, v in headers if k.lower() not in _SKIPPED_HEADERS]
                message = {**message, "headers": _with_header(headers, CACHE_HEADER, b"MISS")}
            elif message["type"] == "http.response.body" and cacheable:
                body = message.get("body", b"")
                size += len(body)
                if size > MAX_BODY_BYTES:
                    cacheable = False
                    chunks.clear()
                else:
                    chunks.append(body)
            await send(message)

        await self.app(scope, receive, send_miss)
        if not cacheable or status != 200:
            return
        value = _encode(stored_headers, b"".join(chunks))
        if value is None:
            return
        try:
            await get_redis().set(key, value, ex=self.state.ttl_sec)
        except (RedisError, OSError) as exc:
            self._warn.failed("store", exc)

    async def _count(self, field: str) -> None:
        key = stats_key(stats_bucket())
        try:
            async with get_redis().pipeline(transaction=False) as pipe:
                pipe.hincrby(key, field, 1)
                pipe.expire(key, STATS_TTL_SEC)
                await pipe.execute()
        except (RedisError, OSError) as exc:
            self._warn.failed("stats", exc)


def install_response_cache(app: FastAPI) -> ResponseCacheState:
    """Add the middleware inside the trace-id middleware and turn it on in the lifespan.

    Must run before the app serves its first request (the middleware stack is built then).
    The state is also exposed as ``app.state.response_cache`` (tests switch it on).
    """
    if app.middleware_stack is not None:
        raise RuntimeError("install_response_cache() must run before the app starts")
    state = ResponseCacheState()
    # Appended (not add_middleware, which inserts outermost): the trace-id middleware added
    # by create_app() stays outside, so cached replies still get X-Trace-Id and access logs.
    app.user_middleware.append(Middleware(ResponseCacheMiddleware, state=state))
    app.state.response_cache = state

    inner = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(target: Any) -> AsyncIterator[Any]:
        state.enabled = True
        try:
            async with inner(target) as value:
                yield value
        finally:
            state.enabled = False

    app.router.lifespan_context = lifespan
    return state

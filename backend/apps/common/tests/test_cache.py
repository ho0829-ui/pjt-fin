"""Tests for shared Redis public GET response cache (apps.common.cache, D54, D62)."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from unittest import mock

import pytest
from django.conf import settings
from django.core.cache import cache as django_cache
from django.test import override_settings
from redis.exceptions import ConnectionError as RedisConnectionError
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from apps.common import cache as cache_mod
from apps.common.cache import (
    build_cache_key,
    cache_off_key,
    cached_public_get,
    cached_response,
    invalidate,
    reset_cache_state_for_tests,
)
from apps.common.redis import delete_by_prefix, get_redis
from apps.common.renderers import envelope_response


@pytest.fixture(autouse=True)
def _clean_cache_redis() -> Iterator[None]:
    prefix = settings.REDIS_KEY_PREFIX
    assert prefix.startswith("test:")
    delete_by_prefix(prefix)
    reset_cache_state_for_tests()
    django_cache.clear()
    yield
    reset_cache_state_for_tests()
    delete_by_prefix(prefix)
    django_cache.clear()


def _drf_get(path: str) -> Request:
    factory = APIRequestFactory()
    return Request(factory.get(path))


def test_cache_hit_miss_ttl_prefix_and_no_django_cache() -> None:
    req = _drf_get("/api/v1/buildings/os")
    key = build_cache_key(req, "labs")
    assert key.startswith(f"{settings.REDIS_KEY_PREFIX}cache:labs:")

    calls = 0

    def _builder() -> Response:
        nonlocal calls
        calls += 1
        return Response({"slug": "os", "count": calls})

    # Miss -> executes builder and writes to Redis with configured TTL
    r1 = cached_response(req, "labs", _builder, ttl=45)
    assert r1.status_code == 200
    assert r1.data == {"slug": "os", "count": 1}
    assert calls == 1

    redis_client = get_redis()
    assert redis_client.exists(key) == 1
    ttl_left = redis_client.ttl(key)
    assert 1 <= ttl_left <= 45

    # Django's CACHES framework is never touched
    assert django_cache.get(key) is None

    # Hit -> builder not called again
    r2 = cached_response(req, "labs", _builder, ttl=45)
    assert r2.status_code == 200
    assert r2.data == {"slug": "os", "count": 1}
    assert calls == 1


def test_default_ttl_uses_public_cache_ttl_sec_setting() -> None:
    req = _drf_get("/api/v1/campus/map")
    key = build_cache_key(req, "campus")

    with override_settings(PUBLIC_CACHE_TTL_SEC=120):
        res = cached_response(req, "campus", lambda: Response({"buildings": []}))
        assert res.status_code == 200

    ttl_left = get_redis().ttl(key)
    assert 60 < ttl_left <= 120


def test_cache_only_stores_2xx_and_skips_non_get_and_exceptions() -> None:
    calls = 0

    for status_code in (304, 400, 404, 500):
        req = _drf_get(f"/api/v1/experiments/status-{status_code}")
        key = build_cache_key(req, "labs")

        def _make_resp(code: int = status_code) -> Response:
            nonlocal calls
            calls += 1
            return Response({"status": code}, status=code)

        r1 = cached_response(req, "labs", _make_resp)
        r2 = cached_response(req, "labs", _make_resp)
        assert r1.status_code == status_code
        assert r2.status_code == status_code
        assert get_redis().exists(key) == 0
    assert calls == 8

    # Builder exceptions propagate without caching
    req_err = _drf_get("/api/v1/experiments/boom")
    with pytest.raises(RuntimeError, match="boom"):
        cached_response(req_err, "labs", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert get_redis().exists(build_cache_key(req_err, "labs")) == 0

    # Non-GET requests bypass cache completely
    factory = APIRequestFactory()
    post_req = Request(factory.post("/api/v1/experiments/os", {}, format="json"))
    post_calls = 0

    def _post_builder() -> Response:
        nonlocal post_calls
        post_calls += 1
        return Response({"ok": True}, status=201)

    cached_response(post_req, "labs", _post_builder)
    cached_response(post_req, "labs", _post_builder)
    assert post_calls == 2
    assert get_redis().exists(build_cache_key(post_req, "labs")) == 0


def test_control_cache_off_bypasses_both_read_and_write_regardless_of_demo_flag() -> None:
    req = _drf_get("/api/v1/concepts")
    key = build_cache_key(req, "labs")
    redis_client = get_redis()

    # Pre-populate cache entry
    r_seed = cached_response(req, "labs", lambda: Response({"version": 1}))
    assert r_seed.data == {"version": 1}
    assert redis_client.exists(key) == 1

    # Enable control:cache_off without CONTROL_ROOM_DEMO -> must bypass BOTH read and write
    redis_client.set(cache_off_key(), "1", ex=30)
    calls = 0

    def _live_builder() -> Response:
        nonlocal calls
        calls += 1
        return Response({"version": 2, "call": calls})

    # Delete cached key to also verify write is skipped
    req_fresh = _drf_get("/api/v1/concepts/fresh")
    key_fresh = build_cache_key(req_fresh, "labs")

    with override_settings(CONTROL_ROOM_DEMO=False):
        r_bypass_read = cached_response(req, "labs", _live_builder)
        r_bypass_write = cached_response(req_fresh, "labs", _live_builder)

    assert r_bypass_read.data == {"version": 2, "call": 1}
    assert r_bypass_write.data == {"version": 2, "call": 2}
    # Existing key was neither served nor overwritten; fresh key was not written
    assert redis_client.exists(key_fresh) == 0

    # Removing control:cache_off resumes normal caching
    redis_client.delete(cache_off_key())
    r_cached = cached_response(req, "labs", _live_builder)
    assert r_cached.data == {"version": 1}
    assert calls == 2


def test_invalidate_by_scope_all_and_isolated_from_other_prefix() -> None:
    redis_client = get_redis()

    r_labs = _drf_get("/api/v1/concepts")
    r_lab = _drf_get("/api/v1/concepts")
    r_lib = _drf_get("/api/v1/library/docs")

    cached_response(r_labs, "labs", lambda: Response({"scope": "labs"}))
    cached_response(r_lab, "lab", lambda: Response({"scope": "lab"}))
    cached_response(r_lib, "library", lambda: Response({"scope": "library"}))

    # Foreign run prefix key in the same Redis DB must never be deleted by invalidate()
    foreign_prefix = f"test:{settings.WORKTREE_SLOT}:other999:"
    foreign_key = f"{foreign_prefix}cache:labs:foreign"
    redis_client.set(foreign_key, '{"status":200,"envelope":false,"data":{}}', ex=60)
    try:
        # Scope invalidation deletes only exact scope ("lab:" does not delete "labs:")
        removed_lab = invalidate("lab")
        assert removed_lab == 1
        assert redis_client.exists(build_cache_key(r_lab, "lab")) == 0
        assert redis_client.exists(build_cache_key(r_labs, "labs")) == 1
        assert redis_client.exists(build_cache_key(r_lib, "library")) == 1
        assert redis_client.exists(foreign_key) == 1

        # Global invalidation deletes remaining scopes under current prefix only
        removed_all = invalidate()
        assert removed_all == 2
        assert redis_client.exists(build_cache_key(r_labs, "labs")) == 0
        assert redis_client.exists(build_cache_key(r_lib, "library")) == 0
        assert redis_client.exists(foreign_key) == 1
    finally:
        redis_client.delete(foreign_key)


def test_query_parameter_order_produces_same_cache_key() -> None:
    allowed = ("building_slug", "tag")
    # Each allowed parameter once (repeats bypass the cache, see the repeat test below)
    req_ab = _drf_get("/api/v1/concepts?building_slug=os&tag=a")
    req_ba = _drf_get("/api/v1/concepts?tag=a&building_slug=os")
    req_other = _drf_get("/api/v1/concepts?building_slug=network&tag=a")

    assert build_cache_key(req_ab, "labs", allowed) == build_cache_key(req_ba, "labs", allowed)
    assert build_cache_key(req_ab, "labs", allowed) != build_cache_key(req_other, "labs", allowed)

    calls = 0

    def _builder() -> Response:
        nonlocal calls
        calls += 1
        return Response({"concepts": ["os"], "calls": calls})

    r1 = cached_response(req_ab, "labs", _builder, query_params=allowed)
    r2 = cached_response(req_ba, "labs", _builder, query_params=allowed)
    assert r1.data == r2.data == {"concepts": ["os"], "calls": 1}
    assert calls == 1


def test_redis_failure_falls_back_to_builder_and_logs_state_transitions(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level("INFO", logger="apps.common.cache")
    req = _drf_get("/api/v1/buildings/os")
    clock = {"now": 1000.0}
    monkeypatch.setattr(cache_mod, "_monotonic", lambda: clock["now"])

    broken_client = mock.MagicMock()
    broken_client.exists.side_effect = RedisConnectionError("redis down")

    with mock.patch.object(cache_mod, "get_redis", return_value=broken_client) as get_redis_mock:
        r1 = cached_response(req, "labs", lambda: Response({"live": 1}))
        # Inside the bypass window Redis is not touched at all (no per-request timeout)
        clock["now"] += cache_mod.REDIS_BYPASS_SEC - 0.1
        r2 = cached_response(req, "labs", lambda: Response({"live": 2}))
        assert get_redis_mock.call_count == 1
        assert broken_client.exists.call_count == 1
        # After the window Redis is tried again; still down -> no second warning
        clock["now"] += 0.2
        r3 = cached_response(req, "labs", lambda: Response({"live": 3}))
        assert broken_client.exists.call_count == 2

    assert r1.data == {"live": 1}
    assert r2.data == {"live": 2}
    assert r3.data == {"live": 3}
    warns = [r for r in caplog.records if "cache redis unavailable" in r.message]
    assert len(warns) == 1

    # Recovery (after the window) logs INFO once and resumes caching
    clock["now"] += cache_mod.REDIS_BYPASS_SEC + 0.1
    r4 = cached_response(req, "labs", lambda: Response({"live": 4}))
    r5 = cached_response(req, "labs", lambda: Response({"live": 5}))
    assert r4.data == {"live": 4}
    assert r5.data == {"live": 4}
    recoveries = [r for r in caplog.records if "cache redis recovered" in r.message]
    assert len(recoveries) == 1


def test_cached_public_get_decorator_works_with_drf_apiview_and_envelope_renderer() -> None:
    calls = 0

    class _SamplePublicView(APIView):
        @cached_public_get("labs", ttl=30, query_params=("with_meta",))
        def get(self, request: Request) -> Response:
            nonlocal calls
            calls += 1
            if request.query_params.get("with_meta") == "1":
                return envelope_response({"items": [1, 2]}, meta={"calls": calls})
            return Response({"items": [1, 2], "calls": calls})

    view = _SamplePublicView.as_view()
    factory = APIRequestFactory()

    # Plain Response -> rendered as {"data": ..., "meta": {}} identically on miss & hit
    resp1 = view(factory.get("/api/v1/sample"))
    resp1.render()
    resp2 = view(factory.get("/api/v1/sample"))
    resp2.render()
    assert resp1.status_code == 200
    assert resp2.status_code == 200
    assert resp1.content == resp2.content
    assert calls == 1

    # envelope_response -> preserved without double-wrapping on hit
    m1 = view(factory.get("/api/v1/sample?with_meta=1"))
    m1.render()
    m2 = view(factory.get("/api/v1/sample?with_meta=1"))
    m2.render()
    assert m1.content == m2.content
    assert b'"meta":{"calls":2}' in m2.content
    assert calls == 2


def test_invalid_scope_and_ttl_rejected() -> None:
    req = _drf_get("/api/v1/concepts")
    for bad_scope in ("", "a:b", "labs*", "LABS", "../x", "1", "9labs"):
        with pytest.raises(ValueError, match="scope"):
            build_cache_key(req, bad_scope)
        with pytest.raises(ValueError, match="scope"):
            invalidate(bad_scope)

    for bad_ttl in (0, -5):
        with pytest.raises(ValueError, match="ttl"):
            cached_response(req, "labs", lambda: Response({}), ttl=bad_ttl)


def test_unserializable_payload_is_served_uncached(caplog: pytest.LogCaptureFixture) -> None:
    req = _drf_get("/api/v1/concepts/odd")
    key = build_cache_key(req, "labs")
    payload = {"value": object()}

    with caplog.at_level("WARNING", logger="apps.common.cache"):
        res = cached_response(req, "labs", lambda: Response(payload))

    assert res.status_code == 200
    assert res.data is payload
    assert get_redis().exists(key) == 0
    assert any("unserializable payload" in r.message for r in caplog.records)


def test_query_params_allow_list_bypasses_unknown_params_and_long_values() -> None:
    """M1: only allow-listed params form the key; anything else never reads or writes Redis."""
    allowed = ("building_slug",)
    calls = 0

    def _builder() -> Response:
        nonlocal calls
        calls += 1
        return Response({"calls": calls})

    base = _drf_get("/api/v1/concepts")
    assert cached_response(base, "labs", _builder, query_params=allowed).data == {"calls": 1}

    # Unknown params (alone or mixed with allowed ones): builder every time, nothing stored,
    # and the already cached entry for the bare path is not served either.
    for path in ("/api/v1/concepts?x=1", "/api/v1/concepts?building_slug=os&x=2"):
        req = _drf_get(path)
        assert build_cache_key(req, "labs", allowed) is None
        before = calls
        cached_response(req, "labs", _builder, query_params=allowed)
        cached_response(req, "labs", _builder, query_params=allowed)
        assert calls == before + 2
    keys = list(get_redis().scan_iter(match=f"{settings.REDIS_KEY_PREFIX}cache:labs:*"))
    assert len(keys) == 1

    # Default query_params=() means "no query string at all" may be cached
    assert build_cache_key(_drf_get("/api/v1/campus/map?building_slug=os"), "campus") is None

    # Value length limit: exactly MAX_QUERY_VALUE_LEN is cached, one more bypasses
    ok_value = "a" * cache_mod.MAX_QUERY_VALUE_LEN
    long_value = ok_value + "a"
    ok_req = _drf_get(f"/api/v1/concepts?building_slug={ok_value}")
    long_req = _drf_get(f"/api/v1/concepts?building_slug={long_value}")
    assert build_cache_key(ok_req, "labs", allowed) is not None
    assert build_cache_key(long_req, "labs", allowed) is None
    before = calls
    cached_response(ok_req, "labs", _builder, query_params=allowed)
    cached_response(ok_req, "labs", _builder, query_params=allowed)
    cached_response(long_req, "labs", _builder, query_params=allowed)
    cached_response(long_req, "labs", _builder, query_params=allowed)
    assert calls == before + 3

    with pytest.raises(ValueError, match="query_params"):
        cached_response(base, "labs", _builder, query_params="building_slug")


def test_body_over_limit_is_served_but_not_stored(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cache_mod, "MAX_BODY_BYTES", 200)
    small_req = _drf_get("/api/v1/concepts/small")
    big_req = _drf_get("/api/v1/concepts/big")
    big_payload = {"concepts": ["x" * 50 for _ in range(10)]}

    with caplog.at_level("WARNING", logger="apps.common.cache"):
        cached_response(small_req, "labs", lambda: Response({"ok": 1}))
        r1 = cached_response(big_req, "labs", lambda: Response(big_payload))
        r2 = cached_response(big_req, "labs", lambda: Response(big_payload))

    assert r1.data == r2.data == big_payload
    assert get_redis().exists(build_cache_key(small_req, "labs")) == 1
    assert get_redis().exists(build_cache_key(big_req, "labs")) == 0
    assert len([r for r in caplog.records if "body over" in r.message]) == 1


def test_authenticated_requests_never_store_but_may_read_public_entries() -> None:
    """L2: responses built for logged-in users or guests are not stored."""
    calls = 0

    class _View(APIView):
        permission_classes = [AllowAny]

        @cached_public_get("labs")
        def get(self, request: Request) -> Response:
            nonlocal calls
            calls += 1
            user = request.user
            return Response({"calls": calls, "authed": bool(user.is_authenticated)})

    view = _View.as_view()
    factory = APIRequestFactory()
    path = "/api/v1/experiments/os-sched"
    key = build_cache_key(_drf_get(path), "labs")
    member = SimpleNamespace(is_authenticated=True, is_active=True)
    guest = SimpleNamespace(is_authenticated=True, is_active=True, is_guest=True)

    for fake_user in (member, guest):
        req = factory.get(path)
        force_authenticate(req, user=fake_user)
        res = view(req)
        assert res.data["authed"] is True
        assert get_redis().exists(key) == 0
    assert calls == 2

    anon = view(factory.get(path))
    assert anon.data == {"calls": 3, "authed": False}
    assert get_redis().exists(key) == 1

    # An authenticated request may read the anonymous (public) entry
    req = factory.get(path)
    force_authenticate(req, user=member)
    assert view(req).data == {"calls": 3, "authed": False}
    assert calls == 3


def test_decorator_must_be_innermost_below_api_view() -> None:
    """L3: outside @api_view the decorator sees a Django HttpRequest and fails loudly."""

    @api_view(["GET"])
    @permission_classes([AllowAny])
    @cached_public_get("labs")
    def inner(request: Request) -> Response:
        return Response({"fn": "inner"})

    @cached_public_get("labs")
    @api_view(["GET"])
    @permission_classes([AllowAny])
    def outer(request: Request) -> Response:
        return Response({"fn": "outer"})

    factory = APIRequestFactory()
    for _ in range(2):  # miss then hit, both render through @api_view
        res = inner(factory.get("/api/v1/fn-inner"))
        res.render()
        assert res.status_code == 200
        assert b'"fn":"inner"' in res.content

    with pytest.raises(TypeError, match="innermost"):
        outer(factory.get("/api/v1/fn-outer"))
    with pytest.raises(TypeError, match="DRF Request"):
        cached_response(object(), "labs", lambda: Response({}))


def test_django_cache_key_prefix_does_not_share_cache_namespace() -> None:
    """L5: Django CACHES keys (dj:1:*) never collide with cache:{scope}:* or invalidate()."""
    from config.settings import base as base_settings

    assert base_settings.CACHES["default"]["KEY_PREFIX"] == "dj"
    redis_client = get_redis()
    django_style_key = f"{settings.REDIS_KEY_PREFIX}dj:1:probe"
    redis_client.set(django_style_key, "1", ex=60)
    try:
        invalidate()
        assert redis_client.exists(django_style_key) == 1
    finally:
        redis_client.delete(django_style_key)


def test_repeated_allowed_query_param_bypasses_cache() -> None:
    """An allowed parameter sent twice never forms a key (views read only one value)."""
    allowed = ("building_slug",)
    redis_client = get_redis()
    cache_pattern = f"{settings.REDIS_KEY_PREFIX}cache:*"
    calls = 0

    def _builder() -> Response:
        nonlocal calls
        calls += 1
        return Response({"calls": calls})

    for path in (
        "/api/v1/concepts?building_slug=os&building_slug=os",
        "/api/v1/concepts?building_slug=os&building_slug=db",
    ):
        assert build_cache_key(_drf_get(path), "labs", allowed) is None

    repeated = "/api/v1/concepts?building_slug=os&building_slug=os"
    cached_response(_drf_get(repeated), "labs", _builder, query_params=allowed)
    cached_response(_drf_get(repeated), "labs", _builder, query_params=allowed)
    assert calls == 2
    assert list(redis_client.scan_iter(match=cache_pattern)) == []

    # Same through the decorator on a DRF view
    view_calls = 0

    class _ConceptView(APIView):
        authentication_classes = []
        permission_classes = [AllowAny]

        @cached_public_get("labs", query_params=allowed)
        def get(self, request: Request) -> Response:
            nonlocal view_calls
            view_calls += 1
            return Response({"calls": view_calls})

    view = _ConceptView.as_view()
    factory = APIRequestFactory()
    view(factory.get(repeated))
    view(factory.get(repeated))
    assert view_calls == 2
    assert list(redis_client.scan_iter(match=cache_pattern)) == []

    # A single occurrence is still cached and hit
    single = "/api/v1/concepts?building_slug=os"
    view(factory.get(single))
    view(factory.get(single))
    assert view_calls == 3
    assert len(list(redis_client.scan_iter(match=cache_pattern))) == 1

"""Real responses of every auth/me operation validate against docs/openapi/core.yaml."""

from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import jsonschema
import yaml
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from tests.auth.conftest import (
    API,
    ORIGIN,
    STRONG_PASSWORD,
    TEST_INTERNAL_TOKEN,
    MemoryMailer,
    bearer,
)

from campus_common.redis import AUTH_FAIL_TTL_SEC, auth_fail_key, get_redis

OPENAPI_DIR = Path(__file__).resolve().parents[4] / "docs" / "openapi"
CORE_URI = (OPENAPI_DIR / "core.yaml").as_uri()
COMMON_URI = (OPENAPI_DIR / "components" / "common.yaml").as_uri()


def _registry() -> Registry:
    registry = Registry()
    for path, uri in (
        (OPENAPI_DIR / "core.yaml", CORE_URI),
        (OPENAPI_DIR / "components" / "common.yaml", COMMON_URI),
    ):
        contents = yaml.safe_load(path.read_text(encoding="utf-8"))
        resource = Resource.from_contents(contents, default_specification=DRAFT202012)
        registry = registry.with_resource(uri, resource)
    return registry


_REGISTRY = _registry()
_CORE = yaml.safe_load((OPENAPI_DIR / "core.yaml").read_text(encoding="utf-8"))


def _absolute(ref: str, base_uri: str) -> str:
    target, _, pointer = ref.partition("#")
    if not target:
        return f"{base_uri}#{pointer}"
    return f"{COMMON_URI if target.endswith('common.yaml') else CORE_URI}#{pointer}"


def _validate(path: str, method: str, response: httpx.Response) -> None:
    operation = _CORE["paths"][path][method]
    status = str(response.status_code)
    assert status in operation["responses"], f"{method.upper()} {path} -> undocumented {status}"
    documented = operation["responses"][status]
    base_uri = CORE_URI
    if "$ref" in documented:
        absolute = _absolute(documented["$ref"], base_uri)
        base_uri = absolute.partition("#")[0]
        documented = _REGISTRY.resolver().lookup(absolute).contents
    content = documented.get("content")
    if content is None:
        assert response.content == b""
        return
    schema_ref = _absolute(content["application/json"]["schema"]["$ref"], base_uri)
    validator = jsonschema.Draft202012Validator(
        {"$ref": schema_ref},
        registry=_REGISTRY,
        format_checker=jsonschema.FormatChecker(),
    )
    validator.validate(response.json())


async def test_auth_and_me_responses_match_core_yaml(
    client: httpx.AsyncClient,
    mailer: MemoryMailer,
) -> None:
    email = f"contract-{uuid4().hex[:8]}@example.com"
    checks: list[tuple[str, str, httpx.Response]] = []

    def check(path: str, method: str, response: httpx.Response) -> Any:
        checks.append((path, method, response))
        _validate(path, method, response)
        return response

    signup_body = {"email": email, "password": STRONG_PASSWORD, "nickname": "계약검증"}
    signup = check(
        "/api/v1/auth/signup", "post", await client.post(f"{API}/auth/signup", json=signup_body)
    )
    access = signup.json()["data"]["access_token"]
    check("/api/v1/auth/signup", "post", await client.post(f"{API}/auth/signup", json=signup_body))
    check(
        "/api/v1/auth/signup",
        "post",
        await client.post(f"{API}/auth/signup", json={**signup_body, "password": "x"}),
    )
    token = mailer.last_token()
    check(
        "/api/v1/auth/verify-email",
        "post",
        await client.post(f"{API}/auth/verify-email", json={"token": token}),
    )
    check(
        "/api/v1/auth/verify-email",
        "post",
        await client.post(f"{API}/auth/verify-email", json={"token": token}),
    )
    check(
        "/api/v1/auth/verify-email/resend",
        "post",
        await client.post(f"{API}/auth/verify-email/resend", json={"email": email}),
    )
    check(
        "/api/v1/auth/login",
        "post",
        await client.post(f"{API}/auth/login", json={"email": email, "password": STRONG_PASSWORD}),
    )
    check(
        "/api/v1/auth/login",
        "post",
        await client.post(f"{API}/auth/login", json={"email": email, "password": "wrong999"}),
    )
    await get_redis().set(auth_fail_key(email), 5, ex=AUTH_FAIL_TTL_SEC)
    check(
        "/api/v1/auth/login",
        "post",
        await client.post(f"{API}/auth/login", json={"email": email, "password": "wrong999"}),
    )
    await get_redis().delete(auth_fail_key(email))
    check("/api/v1/auth/refresh", "post", await client.post(f"{API}/auth/refresh", headers=ORIGIN))
    check("/api/v1/auth/refresh", "post", await client.post(f"{API}/auth/refresh"))
    check(
        "/api/v1/auth/password/forgot",
        "post",
        await client.post(f"{API}/auth/password/forgot", json={"email": email}),
    )
    reset_token = mailer.last_token()
    check(
        "/api/v1/auth/password/reset",
        "post",
        await client.post(
            f"{API}/auth/password/reset", json={"token": reset_token, "new_password": "fresh2026"}
        ),
    )
    check(
        "/api/v1/auth/password/reset",
        "post",
        await client.post(
            f"{API}/auth/password/reset", json={"token": reset_token, "new_password": "fresh2026"}
        ),
    )
    check(
        "/api/v1/auth/guest",
        "post",
        await client.post(f"{API}/auth/guest", json={"nickname": "관객1"}),
    )
    check(
        "/api/v1/auth/test-token",
        "post",
        await client.post(
            f"{API}/auth/test-token",
            json={"count": 1},
            headers={"X-Internal-Token": TEST_INTERNAL_TOKEN},
        ),
    )
    check(
        "/api/v1/auth/test-token",
        "post",
        await client.post(f"{API}/auth/test-token", json={"count": 1}),
    )
    check("/api/v1/me", "get", await client.get(f"{API}/me", headers=bearer(access)))
    check(
        "/api/v1/me",
        "patch",
        await client.patch(f"{API}/me", json={"nickname": "새이름"}, headers=bearer(access)),
    )
    check("/api/v1/me", "delete", await client.delete(f"{API}/me", headers=bearer(access)))
    check("/api/v1/me", "get", await client.get(f"{API}/me", headers=bearer(access)))
    check("/api/v1/auth/logout", "post", await client.post(f"{API}/auth/logout", headers=ORIGIN))
    check("/api/v1/auth/logout", "post", await client.post(f"{API}/auth/logout"))
    start = await client.get(f"{API}/auth/google/start")
    check("/api/v1/auth/google/start", "get", start)
    check(
        "/api/v1/auth/google/callback",
        "get",
        await client.get(f"{API}/auth/google/callback", params={"error": "access_denied"}),
    )

    statuses = {(path, method, response.status_code) for path, method, response in checks}
    assert ("/api/v1/auth/login", "post", 423) in statuses
    assert ("/api/v1/auth/signup", "post", 409) in statuses
    assert ("/api/v1/me", "delete", 204) in statuses

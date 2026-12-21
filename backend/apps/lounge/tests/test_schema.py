"""OpenAPI declarations of the lounge cursor lists match the real response envelope."""

from __future__ import annotations

from typing import Any

import pytest
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient

from apps.lounge.tests.conftest import auth

pytestmark = pytest.mark.django_db


def _resolve(schema: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    ref = node.get("$ref")
    if ref is None:
        return node
    name = ref.rsplit("/", 1)[-1]
    return schema["components"]["schemas"][name]


def _list_200(schema: dict[str, Any], path: str) -> dict[str, Any]:
    body = schema["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]
    return _resolve(schema, body["schema"])


@pytest.mark.parametrize(
    ("path", "domain_key", "item_component"),
    [
        ("/api/v1/posts", "posts", "PostListItem"),
        ("/api/v1/posts/{post_id}/comments", "comments", "Comment"),
    ],
)
def test_cursor_list_schema_declares_domain_key_and_next_cursor(
    path: str, domain_key: str, item_component: str
) -> None:
    schema = SchemaGenerator().get_schema(request=None, public=True)
    assert schema is not None
    envelope = _list_200(schema, path)

    assert envelope["required"] == ["data", "meta"]
    data = envelope["properties"]["data"]
    assert data["type"] == "object"
    assert data["required"] == [domain_key]
    items = data["properties"][domain_key]
    assert items["type"] == "array"
    assert items["items"] == {"$ref": f"#/components/schemas/{item_component}"}

    meta = envelope["properties"]["meta"]
    assert meta["required"] == ["next_cursor"]
    assert meta["properties"]["next_cursor"] == {"type": "string", "nullable": True}


def test_cursor_list_schema_matches_real_response(api_client: APIClient, make_user: Any) -> None:
    user = make_user("schemawriter")
    created = api_client.post(
        "/api/v1/posts",
        {"category": "free", "title": "스키마 확인", "body": "본문"},
        format="json",
        **auth(user),
    )
    assert created.status_code == 201
    post_id = created.json()["data"]["id"]
    commented = api_client.post(
        f"/api/v1/posts/{post_id}/comments", {"body": "댓글"}, format="json", **auth(user)
    )
    assert commented.status_code == 201

    schema = SchemaGenerator().get_schema(request=None, public=True)
    assert schema is not None
    cases = [
        ("/api/v1/posts", "/api/v1/posts?limit=1", "posts"),
        (
            "/api/v1/posts/{post_id}/comments",
            f"/api/v1/posts/{post_id}/comments?limit=1",
            "comments",
        ),
    ]
    for schema_path, url, domain_key in cases:
        envelope = _list_200(schema, schema_path)
        body = api_client.get(url).json()
        assert set(body) == set(envelope["properties"])
        assert set(body["data"]) == set(envelope["properties"]["data"]["properties"])
        assert set(body["meta"]) >= set(envelope["properties"]["meta"]["required"])
        item_schema = _resolve(
            schema, envelope["properties"]["data"]["properties"][domain_key]["items"]
        )
        assert len(body["data"][domain_key]) == 1
        assert set(body["data"][domain_key][0]) == set(item_schema["properties"])

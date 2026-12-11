"""``ta_messages`` records and ``GET /ai/v1/ta/conversations/{id}`` (own conversations only)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import jsonschema
import yaml
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from tests.ta_helpers import CHAT, TaEnv, answer_text, bearer, create_user, fetch_all, parse_sse

AI_OPENAPI_PATH = Path(__file__).resolve().parents[3] / "docs" / "openapi" / "ai.yaml"
QUESTION = "RR이랑 SJF 중에 평균 대기 시간이 더 짧은 건 뭐야?"


def _validator(schema_name: str) -> jsonschema.Draft202012Validator:
    spec = yaml.safe_load(AI_OPENAPI_PATH.read_text(encoding="utf-8"))
    common = yaml.safe_load(
        (AI_OPENAPI_PATH.parent / "components" / "common.yaml").read_text(encoding="utf-8")
    )
    registry = Registry().with_resources(
        [
            ("urn:ai", Resource.from_contents(spec, default_specification=DRAFT202012)),
            (
                "urn:ai/components/common.yaml",
                Resource.from_contents(common, default_specification=DRAFT202012),
            ),
        ]
    )
    return jsonschema.Draft202012Validator(
        {"$ref": f"urn:ai#/components/schemas/{schema_name}"}, registry=registry
    )


async def _chat(env: TaEnv, token: str, **body: Any) -> list[tuple[str, Any]]:
    payload = {"experiment_slug": "cpu-scheduling", "message": QUESTION, "hint_level": 1}
    payload.update(body)
    response = await env.client.post(CHAT, json=payload, headers=bearer(token))
    assert response.status_code == 200, response.text
    return parse_sse(response.text)


async def test_messages_are_recorded_with_tokens_latency_and_cache_flag(ta_env: TaEnv) -> None:
    user_id, token = await create_user()
    events = await _chat(ta_env, token, hint_level=2)
    meta, done = events[0][1], dict(events)["done"]

    rows = await fetch_all(
        "SELECT conversation_id, experiment_id, role, content, hint_level, tokens_in, "
        "tokens_out, cache_hit, latency_ms FROM ta_messages WHERE user_id = :u ORDER BY id",
        u=user_id,
    )
    assert [r.role for r in rows] == ["user", "assistant"]
    user_row, assistant = rows
    assert str(user_row.conversation_id) == meta["conversation_id"]
    assert user_row.experiment_id == ta_env.seeded.experiments["cpu-scheduling"]
    assert (user_row.content, user_row.hint_level, user_row.tokens_in) == (QUESTION, 2, 0)
    assert assistant.content == answer_text(events)
    assert (assistant.tokens_in, assistant.tokens_out) == (done["tokens_in"], done["tokens_out"])
    assert assistant.cache_hit is False and assistant.hint_level == 2
    assert assistant.latency_ms is not None and assistant.latency_ms >= 0


async def test_get_own_conversation_matches_contract(ta_env: TaEnv) -> None:
    _, token = await create_user()
    first = await _chat(ta_env, token)
    conversation_id = first[0][1]["conversation_id"]
    second = await _chat(ta_env, token, conversation_id=conversation_id, hint_level=3)
    assert second[0][1]["conversation_id"] == conversation_id

    response = await ta_env.client.get(
        f"/ai/v1/ta/conversations/{conversation_id}", headers=bearer(token)
    )
    assert response.status_code == 200
    body = response.json()
    _validator("TaConversationResponse").validate(body)
    data = body["data"]
    assert data["conversation_id"] == conversation_id
    assert data["experiment_slug"] == "cpu-scheduling"
    assert [(m["role"], m["hint_level"], m["cache_hit"]) for m in data["messages"]] == [
        ("user", 1, None),
        ("assistant", 1, False),
        ("user", 3, None),
        ("assistant", 3, False),
    ]
    assert data["messages"][3]["content"] == answer_text(second)
    assert "tokens_in" not in data["messages"][1] and "latency_ms" not in data["messages"][1]


async def test_someone_elses_or_unknown_conversation_is_404(ta_env: TaEnv) -> None:
    _, owner_token = await create_user()
    conversation_id = (await _chat(ta_env, owner_token))[0][1]["conversation_id"]
    _, other_token = await create_user()

    for cid in (conversation_id, str(uuid.uuid4())):
        response = await ta_env.client.get(
            f"/ai/v1/ta/conversations/{cid}", headers=bearer(other_token)
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"
    # Nor can it be continued by someone else.
    response = await ta_env.client.post(
        CHAT,
        json={"message": QUESTION, "hint_level": 1, "conversation_id": conversation_id},
        headers=bearer(other_token),
    )
    assert response.status_code == 404


async def test_invalid_conversation_id_is_400(ta_env: TaEnv) -> None:
    _, token = await create_user()
    response = await ta_env.client.get("/ai/v1/ta/conversations/nope", headers=bearer(token))
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_conversation_stays_on_its_experiment(ta_env: TaEnv) -> None:
    _, token = await create_user()
    conversation_id = (await _chat(ta_env, token))[0][1]["conversation_id"]
    for slug in ("round-robin", None):
        response = await ta_env.client.post(
            CHAT,
            json={
                "experiment_slug": slug,
                "message": QUESTION,
                "hint_level": 1,
                "conversation_id": conversation_id,
            },
            headers=bearer(token),
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"]["errors"][0]["loc"] == [
            "body",
            "conversation_id",
        ]

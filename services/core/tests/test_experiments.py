"""F-LAB 실험 조회 API: GET /experiments/{slug}, GET /experiments/{slug}/questions."""

import json
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import jsonschema
import pytest
import yaml
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from tests._fixtures import DbClient

from campus_common.models import (
    Building,
    Concept,
    Experiment,
    ExperimentConcept,
    ExperimentType,
    Question,
)

OPENAPI_DIR = Path(__file__).resolve().parents[3] / "docs" / "openapi"
CORE_YAML_URI = (OPENAPI_DIR / "core.yaml").as_uri()

CPU_CONTENT = "## 개념 소개\n\nRR은 퀀텀마다 CPU를 넘긴다.\n"

CPU_CONFIG = {
    "algorithm": "RR",
    "quantum": 2,
    "context_switch": 0,
    "processes": [
        {"id": "P1", "arrival": 0, "burst": 14},
        {"id": "P2", "arrival": 1, "burst": 3},
    ],
}


def _retrieve(uri: str) -> Resource:
    # as_uri() 는 공백·한글을 퍼센트 인코딩한다 → 되돌려서 연다
    path = Path(unquote(urlparse(uri).path))
    raw = path.read_text(encoding="utf-8")
    contents = json.loads(raw) if path.suffix == ".json" else yaml.safe_load(raw)
    return Resource.from_contents(contents, default_specification=DRAFT202012)


def assert_matches_openapi(body: Any, schema_name: str) -> None:
    """응답 본문이 docs/openapi/core.yaml 의 components.schemas[schema_name] 을 통과해야 한다."""
    validator = jsonschema.Draft202012Validator(
        {"$ref": f"{CORE_YAML_URI}#/components/schemas/{schema_name}"},
        registry=Registry(retrieve=_retrieve),  # type: ignore[call-arg]
        format_checker=jsonschema.FormatChecker(),
    )
    validator.validate(body)


async def _seed(db: DbClient) -> dict[str, int]:
    s = db.session
    building = Building(
        slug="os",
        kind="lab",
        name="운영체제 연구동",
        status="open",
        map_slot="lab-1",
        color="#4F7DF3",
    )
    s.add_all(
        [
            building,
            ExperimentType(key="cpu_scheduler", name="CPU 스케줄러", config_schema={}),
        ]
    )
    await s.flush()
    published = Experiment(
        slug="cpu-scheduling",
        building_id=building.id,
        type_key="cpu_scheduler",
        title="CPU 스케줄링",
        config=CPU_CONFIG,
        content=CPU_CONTENT,
        is_flagship=True,
        difficulty=2,
        content_path="content/os/cpu-scheduling.md",
        content_hash="0" * 64,
        status="published",
    )
    draft = Experiment(
        slug="draft-exp",
        building_id=building.id,
        type_key="cpu_scheduler",
        title="검수 전 실험",
        config=CPU_CONFIG,
        difficulty=1,
        content_path="content/os/draft-exp.md",
        content_hash="1" * 64,
        status="draft",
    )
    c_rr = Concept(slug="round-robin", name="라운드 로빈", building_id=building.id)
    c_cpu = Concept(slug="cpu-scheduling", name="CPU 스케줄링", building_id=building.id)
    s.add_all([published, draft, c_cpu, c_rr])
    await s.flush()
    s.add_all(
        [
            ExperimentConcept(experiment_id=published.id, concept_id=c_rr.id),
            ExperimentConcept(experiment_id=published.id, concept_id=c_cpu.id),
            Question(
                experiment_id=published.id,
                key="q1",
                kind="predict",
                body="RR과 SJF 중 평균 대기 시간이 더 짧은 것은?",
                choices=["RR", "SJF", "같다"],
                answer="SJF",
                hints=["되묻기", "개념 힌트", "풀이 핵심"],
                explanation="SECRET-EXPLANATION",
                misconception="rr-always-fair",
                source="content",
            ),
            Question(
                experiment_id=published.id,
                key="q2",
                kind="ox",
                body="RR은 항상 공평하다.",
                choices=None,
                answer=False,
                hints=["h1", "h2", "h3"],
                explanation="SECRET-EXPLANATION",
                source="content",
            ),
        ]
    )
    await s.commit()
    return {"published": published.id, "c_rr": c_rr.id, "c_cpu": c_cpu.id}


async def test_experiment_detail_returns_published_experiment(db_client: DbClient) -> None:
    ids = await _seed(db_client)
    res = await db_client.client.get("/api/v1/experiments/cpu-scheduling")

    assert res.status_code == 200
    body = res.json()
    assert_matches_openapi(body, "ExperimentDetailResponse")
    data = body["data"]
    assert data["id"] == ids["published"]
    assert data["building_slug"] == "os"
    assert data["type_key"] == "cpu_scheduler"
    assert data["config"] == CPU_CONFIG
    assert data["is_flagship"] is True
    assert data["content"] == CPU_CONTENT
    # 개념은 id 순
    assert [c["slug"] for c in data["concepts"]] == ["cpu-scheduling", "round-robin"]


async def test_experiment_detail_is_public(db_client: DbClient) -> None:
    await _seed(db_client)
    res = await db_client.client.get("/api/v1/experiments/cpu-scheduling")
    assert res.status_code == 200  # Authorization 헤더 없이


@pytest.mark.parametrize("slug", ["no-such-exp", "draft-exp"])
async def test_experiment_detail_404_for_missing_or_draft(db_client: DbClient, slug: str) -> None:
    await _seed(db_client)
    res = await db_client.client.get(f"/api/v1/experiments/{slug}")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "NOT_FOUND"


async def test_experiment_slug_pattern_is_validated(db_client: DbClient) -> None:
    res = await db_client.client.get("/api/v1/experiments/Bad_Slug")
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_questions_hide_answer_fields(db_client: DbClient) -> None:
    await _seed(db_client)
    res = await db_client.client.get("/api/v1/experiments/cpu-scheduling/questions")

    assert res.status_code == 200
    body = res.json()
    assert_matches_openapi(body, "ExperimentQuestionsResponse")
    questions = body["data"]["questions"]
    assert [q["key"] for q in questions] == ["q1", "q2"]
    assert questions[0]["choices"] == ["RR", "SJF", "같다"]
    assert questions[1]["choices"] is None
    for q in questions:
        assert set(q) == {"id", "key", "kind", "body", "choices"}
    assert "SECRET" not in res.text
    assert "rr-always-fair" not in res.text


async def test_questions_empty_list(db_client: DbClient) -> None:
    ids = await _seed(db_client)
    published = await db_client.session.get(Experiment, ids["published"])
    assert published is not None
    # 퀴즈가 없는 공개 실험
    exp = Experiment(
        slug="no-quiz",
        building_id=published.building_id,
        type_key="cpu_scheduler",
        title="퀴즈 없음",
        config=CPU_CONFIG,
        difficulty=1,
        content_path="content/os/no-quiz.md",
        content_hash="2" * 64,
        status="published",
    )
    db_client.session.add(exp)
    await db_client.session.commit()

    res = await db_client.client.get("/api/v1/experiments/no-quiz/questions")
    assert res.status_code == 200
    assert res.json() == {"data": {"questions": []}}


@pytest.mark.parametrize("slug", ["no-such-exp", "draft-exp"])
async def test_questions_404_for_missing_or_draft(db_client: DbClient, slug: str) -> None:
    await _seed(db_client)
    res = await db_client.client.get(f"/api/v1/experiments/{slug}/questions")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "NOT_FOUND"

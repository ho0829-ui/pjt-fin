"""응답이 docs/openapi/core.yaml 계약을 통과하는지 검사하는 테스트 도우미."""

import json
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import jsonschema
import yaml
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

OPENAPI_DIR = Path(__file__).resolve().parents[3] / "docs" / "openapi"
CORE_YAML_URI = (OPENAPI_DIR / "core.yaml").as_uri()


def _retrieve(uri: str) -> Resource:
    # core.yaml 의 상대 $ref(./components/*.yaml, ./schemas/*.json)를 파일에서 읽는다
    # as_uri() 는 공백·한글을 퍼센트 인코딩한다 → 되돌려서 연다
    path = Path(unquote(urlparse(uri).path))
    raw = path.read_text(encoding="utf-8")
    contents = json.loads(raw) if path.suffix == ".json" else yaml.safe_load(raw)
    return Resource.from_contents(contents, default_specification=DRAFT202012)


def assert_matches_openapi(body: Any, schema_name: str) -> None:
    """body 가 core.yaml 의 components.schemas[schema_name] 을 통과해야 한다."""
    validator = jsonschema.Draft202012Validator(
        {"$ref": f"{CORE_YAML_URI}#/components/schemas/{schema_name}"},
        registry=Registry(retrieve=_retrieve),  # type: ignore[call-arg]
        format_checker=jsonschema.FormatChecker(),
    )
    validator.validate(body)

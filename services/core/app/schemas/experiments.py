"""Pydantic schemas for the `experiments` domain.

docs/openapi/core.yaml 이 진실의 원천이다. 필드 이름·필수 여부를 그대로 맞춘다
(응답이 openapi 스키마를 통과하는지 tests/test_experiments.py 에서 검증).
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

ExperimentTypeKey = Literal[
    "cpu_scheduler", "url_journey", "db_index", "hash_table", "cache_toggle", "panel"
]
QuestionKind = Literal["predict", "choice", "ox"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConceptSummary(_Strict):
    id: int
    slug: str
    name: str


class ExperimentDetail(_Strict):
    """openapi ExperimentDetail (type_key 로 config 형식이 갈리는 oneOf).

    config 는 콘텐츠 동기화가 experiment_types.config_schema 로 검증해 저장한 값을 그대로 내려준다.
    """

    id: int
    slug: str
    building_slug: str
    title: str
    is_flagship: bool
    difficulty: int
    content: str
    concepts: list[ConceptSummary]
    type_key: ExperimentTypeKey
    config: dict[str, Any]


class ExperimentDetailResponse(_Strict):
    data: ExperimentDetail


class QuestionItem(_Strict):
    """퀴즈 공개 필드만. 정답·해설·힌트·오개념 키는 이 모델에 아예 없다."""

    id: int
    key: str
    kind: QuestionKind
    body: str
    choices: list[str] | None


class ExperimentQuestionsData(_Strict):
    questions: list[QuestionItem]


class ExperimentQuestionsResponse(_Strict):
    data: ExperimentQuestionsData

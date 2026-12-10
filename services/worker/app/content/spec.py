"""Parsed, validated content (pure data, no DB) and the issue list used for error reports."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# experiment_types.name (docs/spec/11-experiment-types.md headings). Unknown keys fall back
# to the JSON Schema `title` — a new type ships with simulator code anyway (F-TA-1 Q5).
EXPERIMENT_TYPE_NAMES: dict[str, str] = {
    "cpu_scheduler": "CPU 스케줄링",
    "url_journey": "URL을 치면 일어나는 일",
    "db_index": "인덱스 실험",
    "hash_table": "해시 테이블 실험",
    "cache_toggle": "캐시 끄기",
    "panel": "일반 실험",
}

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
FLAGSHIP_SORT_ORDER = 1
DEFAULT_SORT_ORDER = 100


@dataclass(frozen=True)
class Issue:
    """One validation problem: `path: field: message` (path is repo-relative)."""

    path: str
    field: str
    message: str

    def __str__(self) -> str:
        if self.field:
            return f"{self.path}: {self.field}: {self.message}"
        return f"{self.path}: {self.message}"

    def to_dict(self) -> dict[str, str]:
        return {"path": self.path, "field": self.field, "message": self.message}


@dataclass
class Issues:
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    def error(self, path: str, field_: str, message: str) -> None:
        self.errors.append(Issue(path, field_, message))

    def warn(self, path: str, field_: str, message: str) -> None:
        self.warnings.append(Issue(path, field_, message))

    def extend(self, other: "Issues") -> None:
        self.errors.extend(other.errors)
        self.warnings.extend(other.warnings)


@dataclass(frozen=True)
class ExperimentTypeSpec:
    key: str
    name: str
    config_schema: dict[str, Any]
    path: str


@dataclass(frozen=True)
class BuildingSpec:
    slug: str
    kind: str
    name: str
    status: str
    map_slot: str
    theme: str | None
    module_key: str | None
    color: str
    sort_order: int


@dataclass(frozen=True)
class ConceptSpec:
    slug: str
    name: str
    building: str
    prerequisites: tuple[str, ...]
    path: str
    field: str


@dataclass(frozen=True)
class QuizSpec:
    key: str
    kind: str
    body: str
    choices: list[str] | None
    answer: str | bool
    hints: list[str]
    explanation: str
    misconception: str | None
    golden_bell_ok: bool
    concepts: tuple[str, ...]


@dataclass(frozen=True)
class SourceSpec:
    title: str
    url: str
    license: str


@dataclass(frozen=True)
class ExperimentSpec:
    slug: str
    building: str
    title: str
    type_key: str
    is_flagship: bool
    difficulty: int
    concepts: tuple[str, ...]
    status: str
    config: dict[str, Any]
    # [{id, text, config}] with config = base config merged with the override (Q6)
    misconceptions: list[dict[str, Any]]
    sort_order: int
    quizzes: tuple[QuizSpec, ...]
    sources: tuple[SourceSpec, ...]
    body: str
    content_path: str
    content_hash: str


@dataclass
class ContentBundle:
    root: Path
    types: dict[str, ExperimentTypeSpec] = field(default_factory=dict)
    buildings: dict[str, BuildingSpec] = field(default_factory=dict)
    concepts: dict[str, ConceptSpec] = field(default_factory=dict)
    experiments: dict[str, ExperimentSpec] = field(default_factory=dict)
    # Every experiment slug present on disk (all buildings, even outside --only), so a
    # partial sync never retires or re-homes an experiment whose file still exists.
    all_experiment_slugs: set[str] = field(default_factory=set)
    only: str | None = None

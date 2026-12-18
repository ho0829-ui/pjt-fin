"""Content parsing, validation, and transactional DB synchronization (D40, D53, D56)."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from collections import defaultdict, deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

import jsonschema
import yaml
from django.conf import settings
from django.db import connection, transaction
from redis.exceptions import RedisError

from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.common.cache import invalidate
from apps.common.redis import get_redis, rkey
from apps.common.time import utc_now
from apps.labs.models import (
    Concept,
    ConceptOrigin,
    ConceptPrerequisite,
    ConceptSource,
    Experiment,
    ExperimentConcept,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
)
from apps.quizzes.models import Question, QuestionConcept, QuestionKind, QuestionSource, QuizAttempt

logger = logging.getLogger(__name__)

CONTENT_SYNC_TASK_NAME = "assistant.sync_and_embed_content"
SYNC_ADVISORY_LOCK_KEY = 0x53594E43  # "SYNC"
SYNC_PENDING_STALE_SEC = 3600

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
VALID_BUILDING_KINDS = {choice.value for choice in BuildingKind}
VALID_BUILDING_STATUSES = {choice.value for choice in BuildingStatus}
VALID_EXPERIMENT_STATUSES = {choice.value for choice in ExperimentStatus}
VALID_EXPERIMENT_TYPE_KEYS = {choice.value for choice in ExperimentTypeKey}
VALID_QUESTION_KINDS = {choice.value for choice in QuestionKind}


class SyncUsageError(ValueError):
    """Raised when sync options or root directories are invalid (CLI exit code 2)."""


@dataclass(frozen=True, slots=True)
class SyncIssue:
    file: str
    field: str
    message: str

    def format(self) -> str:
        return f"{self.file}: {self.field}: {self.message}"


@dataclass(slots=True)
class SyncReport:
    status: Literal["ok", "invalid", "conflict"]
    dry_run: bool = False
    only: str | None = None
    force: bool = False
    buildings_created: int = 0
    buildings_updated: int = 0
    types_created: int = 0
    types_updated: int = 0
    concepts_created: int = 0
    concepts_updated: int = 0
    concepts_deleted: int = 0
    concept_prerequisites_changed: int = 0
    experiments_created: int = 0
    experiments_updated: int = 0
    experiments_skipped: int = 0
    experiments_demoted: int = 0
    questions_created: int = 0
    questions_updated: int = 0
    questions_deleted: int = 0
    changed_experiments: list[str] = field(default_factory=list)
    warnings: list[SyncIssue] = field(default_factory=list)
    errors: list[SyncIssue] = field(default_factory=list)

    @property
    def total_changes(self) -> int:
        if self.status != "ok":
            return 0
        return (
            self.buildings_created
            + self.buildings_updated
            + self.types_created
            + self.types_updated
            + self.concepts_created
            + self.concepts_updated
            + self.concepts_deleted
            + self.experiments_created
            + self.experiments_updated
            + self.experiments_demoted
            + self.questions_created
            + self.questions_updated
            + self.questions_deleted
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "dry_run": self.dry_run,
            "only": self.only,
            "force": self.force,
            "total_changes": self.total_changes,
            "buildings_created": self.buildings_created,
            "buildings_updated": self.buildings_updated,
            "types_created": self.types_created,
            "types_updated": self.types_updated,
            "concepts_created": self.concepts_created,
            "concepts_updated": self.concepts_updated,
            "concepts_deleted": self.concepts_deleted,
            "concept_prerequisites_changed": self.concept_prerequisites_changed,
            "experiments_created": self.experiments_created,
            "experiments_updated": self.experiments_updated,
            "experiments_skipped": self.experiments_skipped,
            "experiments_demoted": self.experiments_demoted,
            "questions_created": self.questions_created,
            "questions_updated": self.questions_updated,
            "questions_deleted": self.questions_deleted,
            "changed_experiments": list(self.changed_experiments),
            "warnings": [asdict(item) for item in self.warnings],
            "errors": [asdict(item) for item in self.errors],
        }


@dataclass(frozen=True, slots=True)
class _ParsedBuilding:
    slug: str
    kind: str
    name: str
    status: str
    map_slot: str
    theme: str | None
    module_key: str | None
    color: str
    sort_order: int


@dataclass(frozen=True, slots=True)
class _ParsedExperimentType:
    key: str
    name: str
    config_schema: dict[str, Any]
    validator: jsonschema.Draft202012Validator


@dataclass(frozen=True, slots=True)
class _ParsedConcept:
    slug: str
    name: str
    building_slug: str
    summary: str | None
    prerequisites: tuple[str, ...]
    source_file: str


@dataclass(frozen=True, slots=True)
class _ParsedQuiz:
    key: str
    kind: str
    body: str
    choices: list[str] | None
    answer: Any
    hints: list[str]
    explanation: str
    misconception: str | None
    concepts: tuple[str, ...]
    golden_bell_ok: bool


@dataclass(frozen=True, slots=True)
class _ParsedExperiment:
    slug: str
    building_slug: str
    type_key: str
    title: str
    config: dict[str, Any]
    misconceptions: list[dict[str, Any]]
    is_flagship: bool
    difficulty: int
    concepts: tuple[str, ...]
    sources: list[dict[str, Any]]
    content: str
    content_path: str
    content_hash: str
    status: str
    sort_order: int
    quizzes: tuple[_ParsedQuiz, ...]


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_non_empty_str(value: Any, *, max_len: int | None = None) -> bool:
    if not isinstance(value, str):
        return False
    stripped = value.strip()
    if not stripped:
        return False
    if max_len is not None and len(stripped) > max_len:
        return False
    return True


def _validate_slug(value: Any, *, max_len: int = 160) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value) <= max_len
        and SLUG_RE.fullmatch(value) is not None
    )


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _split_frontmatter(raw_text: str) -> tuple[str, str] | None:
    """Split a markdown document with leading YAML frontmatter delimited by `---`."""
    lines = raw_text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            frontmatter = "".join(lines[1:idx])
            body = "".join(lines[idx + 1 :])
            return frontmatter, body
    return None


def _parse_buildings(
    content_dir: Path,
    errors: list[SyncIssue],
) -> dict[str, _ParsedBuilding]:
    buildings_path = content_dir / "_buildings.yaml"
    rel_file = "_buildings.yaml"
    if not buildings_path.is_file():
        errors.append(SyncIssue(rel_file, "file", "필수 건물 목록 파일이 없어요."))
        return {}

    try:
        loaded = yaml.safe_load(buildings_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        errors.append(SyncIssue(rel_file, "yaml", f"YAML 파싱 실패: {exc}"))
        return {}

    if not isinstance(loaded, dict) or not isinstance(loaded.get("buildings"), list):
        errors.append(SyncIssue(rel_file, "buildings", "`buildings` 리스트가 필요해요."))
        return {}

    parsed: dict[str, _ParsedBuilding] = {}
    for idx, item in enumerate(loaded["buildings"]):
        prefix = f"buildings[{idx}]"
        if not isinstance(item, dict):
            errors.append(SyncIssue(rel_file, prefix, "객체(mapping)여야 해요."))
            continue

        slug = item.get("slug")
        if not _validate_slug(slug, max_len=64):
            errors.append(SyncIssue(rel_file, f"{prefix}.slug", "소문자 slug 형식이어야 해요."))
            continue
        assert isinstance(slug, str)
        if slug in parsed:
            errors.append(SyncIssue(rel_file, f"{prefix}.slug", f"중복된 건물 slug: {slug}"))
            continue

        kind = item.get("kind")
        if kind not in VALID_BUILDING_KINDS:
            errors.append(SyncIssue(rel_file, f"{prefix}.kind", "lab 또는 facility여야 해요."))

        name = item.get("name")
        if not _is_non_empty_str(name, max_len=100):
            errors.append(
                SyncIssue(rel_file, f"{prefix}.name", "비어 있지 않은 문자열(<=100자)이어야 해요.")
            )

        status = item.get("status")
        if status not in VALID_BUILDING_STATUSES:
            errors.append(
                SyncIssue(
                    rel_file, f"{prefix}.status", "open/construction/planned 중 하나여야 해요."
                )
            )

        map_slot = item.get("map_slot")
        if not _is_non_empty_str(map_slot, max_len=50):
            errors.append(
                SyncIssue(
                    rel_file, f"{prefix}.map_slot", "비어 있지 않은 문자열(<=50자)이어야 해요."
                )
            )

        theme = item.get("theme")
        if theme is not None and not _is_non_empty_str(theme, max_len=50):
            errors.append(
                SyncIssue(rel_file, f"{prefix}.theme", "문자열(<=50자) 또는 null이어야 해요.")
            )

        module_key = item.get("module_key")
        if module_key is not None and not _is_non_empty_str(module_key, max_len=50):
            errors.append(
                SyncIssue(rel_file, f"{prefix}.module_key", "문자열(<=50자) 또는 null이어야 해요.")
            )

        color = item.get("color")
        if not _is_non_empty_str(color, max_len=20):
            errors.append(
                SyncIssue(rel_file, f"{prefix}.color", "비어 있지 않은 문자열(<=20자)이어야 해요.")
            )

        sort_order = item.get("sort_order", 100)
        if not _is_strict_int(sort_order) or sort_order < 0 or sort_order > 32767:
            errors.append(
                SyncIssue(rel_file, f"{prefix}.sort_order", "0 이상 32767 이하 정수여야 해요.")
            )

        if not any(e.file == rel_file and e.field.startswith(prefix) for e in errors):
            parsed[slug] = _ParsedBuilding(
                slug=slug,
                kind=str(kind),
                name=str(name).strip(),
                status=str(status),
                map_slot=str(map_slot).strip(),
                theme=str(theme).strip() if isinstance(theme, str) else None,
                module_key=str(module_key).strip() if isinstance(module_key, str) else None,
                color=str(color).strip(),
                sort_order=int(sort_order),
            )

    return parsed


def _parse_experiment_types(
    schemas_dir: Path,
    errors: list[SyncIssue],
) -> dict[str, _ParsedExperimentType]:
    if not schemas_dir.is_dir():
        errors.append(
            SyncIssue(str(schemas_dir), "directory", "실험 타입 스키마 디렉터리가 없어요.")
        )
        return {}

    parsed: dict[str, _ParsedExperimentType] = {}
    schema_files = sorted(schemas_dir.glob("*.json"))
    if not schema_files:
        errors.append(
            SyncIssue(str(schemas_dir), "files", "실험 타입 JSON Schema 파일이 하나도 없어요.")
        )
        return {}

    for path in schema_files:
        key = path.stem
        rel_file = f"experiment-types/{path.name}"
        if key not in VALID_EXPERIMENT_TYPE_KEYS:
            errors.append(SyncIssue(rel_file, "key", f"지원하지 않는 실험 타입 키예요: {key}"))
            continue

        try:
            schema = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            errors.append(SyncIssue(rel_file, "json", f"JSON 파싱 실패: {exc}"))
            continue

        if not isinstance(schema, dict):
            errors.append(SyncIssue(rel_file, "schema", "JSON Schema 최상위는 객체여야 해요."))
            continue

        try:
            jsonschema.Draft202012Validator.check_schema(schema)
        except jsonschema.SchemaError as exc:
            errors.append(
                SyncIssue(rel_file, "schema", f"유효하지 않은 JSON Schema: {exc.message}")
            )
            continue

        title = schema.get("title")
        name = (
            str(title).strip()[:100]
            if isinstance(title, str) and title.strip()
            else ExperimentTypeKey(key).label
        )
        parsed[key] = _ParsedExperimentType(
            key=key,
            name=name,
            config_schema=schema,
            validator=jsonschema.Draft202012Validator(schema),
        )

    return parsed


def _parse_concepts(
    content_dir: Path,
    buildings: dict[str, _ParsedBuilding],
    errors: list[SyncIssue],
) -> dict[str, _ParsedConcept]:
    parsed: dict[str, _ParsedConcept] = {}
    for subdir in sorted(
        p for p in content_dir.iterdir() if p.is_dir() and not p.name.startswith(".")
    ):
        concepts_path = subdir / "_concepts.yaml"
        if not concepts_path.is_file():
            continue
        building_slug = subdir.name
        rel_file = f"{building_slug}/_concepts.yaml"
        if building_slug not in buildings:
            errors.append(
                SyncIssue(
                    rel_file,
                    "building",
                    f"`_buildings.yaml`에 없는 건물 디렉터리예요: {building_slug}",
                )
            )

        try:
            loaded = yaml.safe_load(concepts_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
            errors.append(SyncIssue(rel_file, "yaml", f"YAML 파싱 실패: {exc}"))
            continue

        if loaded is None:
            continue
        if not isinstance(loaded, list):
            errors.append(SyncIssue(rel_file, "root", "개념 목록은 리스트여야 해요."))
            continue

        for idx, item in enumerate(loaded):
            prefix = f"concepts[{idx}]"
            if not isinstance(item, dict):
                errors.append(SyncIssue(rel_file, prefix, "객체(mapping)여야 해요."))
                continue

            slug = item.get("slug")
            if not _validate_slug(slug, max_len=160):
                errors.append(SyncIssue(rel_file, f"{prefix}.slug", "소문자 slug 형식이어야 해요."))
                continue
            assert isinstance(slug, str)
            if slug in parsed:
                errors.append(
                    SyncIssue(
                        rel_file,
                        f"{prefix}.slug",
                        f"전역 중복 개념 slug({parsed[slug].source_file}와 충돌): {slug}",
                    )
                )
                continue

            name = item.get("name")
            if not _is_non_empty_str(name, max_len=200):
                errors.append(
                    SyncIssue(
                        rel_file, f"{prefix}.name", "비어 있지 않은 문자열(<=200자)이어야 해요."
                    )
                )

            raw_summary = item.get("summary")
            summary: str | None = None
            if raw_summary is not None:
                if not isinstance(raw_summary, str):
                    errors.append(SyncIssue(rel_file, f"{prefix}.summary", "문자열이어야 해요."))
                else:
                    summary = raw_summary.strip()

            raw_prereqs = item.get("prerequisites", [])
            prereqs: list[str] = []
            if raw_prereqs is None:
                raw_prereqs = []
            if not isinstance(raw_prereqs, list):
                errors.append(SyncIssue(rel_file, f"{prefix}.prerequisites", "리스트여야 해요."))
            else:
                seen_prereqs: set[str] = set()
                for p_idx, p_slug in enumerate(raw_prereqs):
                    if not _validate_slug(p_slug, max_len=160):
                        errors.append(
                            SyncIssue(
                                rel_file,
                                f"{prefix}.prerequisites[{p_idx}]",
                                "소문자 slug 문자열이어야 해요.",
                            )
                        )
                        continue
                    assert isinstance(p_slug, str)
                    if p_slug == slug:
                        errors.append(
                            SyncIssue(
                                rel_file,
                                f"{prefix}.prerequisites[{p_idx}]",
                                "자기 자신을 선행 개념으로 지정할 수 없어요.",
                            )
                        )
                        continue
                    if p_slug in seen_prereqs:
                        errors.append(
                            SyncIssue(
                                rel_file,
                                f"{prefix}.prerequisites[{p_idx}]",
                                f"중복된 선행 개념이에요: {p_slug}",
                            )
                        )
                        continue
                    seen_prereqs.add(p_slug)
                    prereqs.append(p_slug)

            if not any(e.file == rel_file and e.field.startswith(prefix) for e in errors):
                parsed[slug] = _ParsedConcept(
                    slug=slug,
                    name=str(name).strip(),
                    building_slug=building_slug,
                    summary=summary,
                    prerequisites=tuple(prereqs),
                    source_file=rel_file,
                )

    # Validate prerequisite existence across all parsed concepts.
    for concept in parsed.values():
        for prereq in concept.prerequisites:
            if prereq not in parsed:
                errors.append(
                    SyncIssue(
                        concept.source_file,
                        f"concepts.{concept.slug}.prerequisites",
                        f"정의되지 않은 선행 개념 slug예요: {prereq}",
                    )
                )

    # Detect prerequisite cycles (Kahn's topological sort).
    in_degree: dict[str, int] = {slug: 0 for slug in parsed}
    dependents: dict[str, list[str]] = defaultdict(list)
    for concept in parsed.values():
        for prereq in concept.prerequisites:
            if prereq in parsed:
                dependents[prereq].append(concept.slug)
                in_degree[concept.slug] += 1

    queue: deque[str] = deque(slug for slug, deg in in_degree.items() if deg == 0)
    visited = 0
    while queue:
        node = queue.popleft()
        visited += 1
        for dep in dependents[node]:
            in_degree[dep] -= 1
            if in_degree[dep] == 0:
                queue.append(dep)

    if visited < len(parsed):
        cycled = sorted(slug for slug, deg in in_degree.items() if deg > 0)
        for slug in cycled:
            errors.append(
                SyncIssue(
                    parsed[slug].source_file,
                    f"concepts.{slug}.prerequisites",
                    f"선행 개념 그래프에 순환이 있어요: {', '.join(cycled)}",
                )
            )

    return parsed


def _validate_schema(
    validator: jsonschema.Draft202012Validator,
    payload: dict[str, Any],
    *,
    rel_file: str,
    field_prefix: str,
    errors: list[SyncIssue],
) -> None:
    schema_errors = sorted(
        validator.iter_errors(payload),
        key=lambda err: list(err.absolute_path),
    )
    for err in schema_errors:
        path = ".".join(str(part) for part in err.absolute_path)
        field_name = f"{field_prefix}.{path}" if path else field_prefix
        errors.append(SyncIssue(rel_file, field_name, err.message))


def _parse_experiments(
    content_dir: Path,
    buildings: dict[str, _ParsedBuilding],
    exp_types: dict[str, _ParsedExperimentType],
    concepts: dict[str, _ParsedConcept],
    only: str | None,
    errors: list[SyncIssue],
) -> dict[str, _ParsedExperiment]:
    parsed: dict[str, _ParsedExperiment] = {}
    subdirs = sorted(p for p in content_dir.iterdir() if p.is_dir() and not p.name.startswith("."))
    for subdir in subdirs:
        building_slug = subdir.name
        if only is not None and building_slug != only:
            continue

        md_files = sorted(
            p for p in subdir.glob("*.md") if p.is_file() and not p.name.startswith("_")
        )
        if md_files and building_slug not in buildings:
            errors.append(
                SyncIssue(
                    f"{building_slug}/",
                    "building",
                    f"`_buildings.yaml`에 없는 건물 디렉터리예요: {building_slug}",
                )
            )

        for md_path in md_files:
            rel_file = f"{building_slug}/{md_path.name}"
            file_errors_start = len(errors)

            try:
                raw_bytes = md_path.read_bytes()
                raw_text = raw_bytes.decode("utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                errors.append(SyncIssue(rel_file, "file", f"파일을 읽을 수 없어요: {exc}"))
                continue

            split = _split_frontmatter(raw_text)
            if split is None:
                errors.append(
                    SyncIssue(rel_file, "frontmatter", "`---` YAML 머리말 블록이 필요해요.")
                )
                continue
            fm_text, body_text = split

            try:
                fm = yaml.safe_load(fm_text)
            except yaml.YAMLError as exc:
                errors.append(SyncIssue(rel_file, "frontmatter", f"YAML 파싱 실패: {exc}"))
                continue

            if not isinstance(fm, dict):
                errors.append(SyncIssue(rel_file, "frontmatter", "머리말은 YAML 객체여야 해요."))
                continue

            slug = fm.get("slug")
            if not _validate_slug(slug, max_len=160):
                errors.append(SyncIssue(rel_file, "slug", "소문자 slug 형식이어야 해요."))
            else:
                assert isinstance(slug, str)
                if slug != md_path.stem:
                    errors.append(
                        SyncIssue(
                            rel_file,
                            "slug",
                            f"파일명({md_path.stem})과 머리말 slug({slug})가 일치해야 해요.",
                        )
                    )
                if slug in parsed:
                    errors.append(SyncIssue(rel_file, "slug", f"중복된 실험 slug예요: {slug}"))

            fm_building = fm.get("building")
            if fm_building != building_slug:
                errors.append(
                    SyncIssue(
                        rel_file,
                        "building",
                        (
                            f"디렉터리({building_slug})와 머리말 building({fm_building})이 "
                            "일치해야 해요."
                        ),
                    )
                )
            elif fm_building not in buildings:
                errors.append(
                    SyncIssue(
                        rel_file,
                        "building",
                        f"`_buildings.yaml`에 없는 건물이에요: {fm_building}",
                    )
                )

            title = fm.get("title")
            if not _is_non_empty_str(title, max_len=200):
                errors.append(
                    SyncIssue(rel_file, "title", "비어 있지 않은 문자열(<=200자)이어야 해요.")
                )

            type_key = fm.get("type")
            parsed_type = exp_types.get(type_key) if isinstance(type_key, str) else None
            if parsed_type is None:
                errors.append(
                    SyncIssue(rel_file, "type", f"정의되지 않은 실험 타입이에요: {type_key}")
                )

            flagship = fm.get("flagship")
            if not isinstance(flagship, bool):
                errors.append(SyncIssue(rel_file, "flagship", "불리언(true/false)이어야 해요."))

            difficulty = fm.get("difficulty")
            if not _is_strict_int(difficulty) or not (1 <= difficulty <= 3):
                errors.append(SyncIssue(rel_file, "difficulty", "1~3 사이 정수여야 해요."))

            status = fm.get("status")
            if status not in VALID_EXPERIMENT_STATUSES:
                errors.append(SyncIssue(rel_file, "status", "draft 또는 published여야 해요."))

            raw_sort = fm.get("sort_order")
            if raw_sort is None:
                sort_order = 1 if flagship is True else 100
            elif not _is_strict_int(raw_sort) or raw_sort < 0 or raw_sort > 32767:
                errors.append(SyncIssue(rel_file, "sort_order", "0 이상 32767 이하 정수여야 해요."))
                sort_order = 100
            else:
                sort_order = int(raw_sort)

            raw_concepts = fm.get("concepts")
            exp_concepts: list[str] = []
            if not isinstance(raw_concepts, list):
                errors.append(SyncIssue(rel_file, "concepts", "개념 slug 리스트여야 해요."))
            else:
                seen_exp_concepts: set[str] = set()
                for c_idx, c_slug in enumerate(raw_concepts):
                    if not isinstance(c_slug, str) or c_slug not in concepts:
                        errors.append(
                            SyncIssue(
                                rel_file,
                                f"concepts[{c_idx}]",
                                f"정의되지 않은 개념 slug예요: {c_slug}",
                            )
                        )
                        continue
                    if c_slug not in seen_exp_concepts:
                        seen_exp_concepts.add(c_slug)
                        exp_concepts.append(c_slug)

            raw_config = fm.get("config")
            config_valid = False
            if not isinstance(raw_config, dict):
                errors.append(SyncIssue(rel_file, "config", "객체(mapping)여야 해요."))
            elif parsed_type is not None:
                before = len(errors)
                _validate_schema(
                    parsed_type.validator,
                    raw_config,
                    rel_file=rel_file,
                    field_prefix="config",
                    errors=errors,
                )
                config_valid = len(errors) == before

            raw_sources = fm.get("sources")
            sources_list: list[dict[str, Any]] = []
            if not isinstance(raw_sources, list):
                errors.append(SyncIssue(rel_file, "sources", "출처 리스트여야 해요."))
            else:
                for s_idx, src in enumerate(raw_sources):
                    if not isinstance(src, dict) or not _is_non_empty_str(src.get("title")):
                        errors.append(
                            SyncIssue(
                                rel_file,
                                f"sources[{s_idx}]",
                                "객체이며 비어 있지 않은 `title`이 필요해요.",
                            )
                        )
                        continue
                    entry: dict[str, Any] = {"title": str(src["title"]).strip()}
                    if src.get("url") is not None:
                        if not isinstance(src["url"], str):
                            errors.append(
                                SyncIssue(rel_file, f"sources[{s_idx}].url", "문자열이어야 해요.")
                            )
                        else:
                            entry["url"] = src["url"].strip()
                    if src.get("license") is not None:
                        if not isinstance(src["license"], str):
                            errors.append(
                                SyncIssue(
                                    rel_file, f"sources[{s_idx}].license", "문자열이어야 해요."
                                )
                            )
                        else:
                            entry["license"] = src["license"].strip()
                    sources_list.append(entry)

            raw_misconceptions = fm.get("misconceptions", [])
            if raw_misconceptions is None:
                raw_misconceptions = []
            misconceptions_list: list[dict[str, Any]] = []
            misconception_ids: set[str] = set()
            if not isinstance(raw_misconceptions, list):
                errors.append(SyncIssue(rel_file, "misconceptions", "리스트여야 해요."))
            else:
                for m_idx, mc in enumerate(raw_misconceptions):
                    m_prefix = f"misconceptions[{m_idx}]"
                    if not isinstance(mc, dict):
                        errors.append(SyncIssue(rel_file, m_prefix, "객체여야 해요."))
                        continue
                    mc_id = mc.get("id")
                    mc_text = mc.get("text")
                    mc_cfg = mc.get("config")
                    if not _is_non_empty_str(mc_id, max_len=100):
                        errors.append(
                            SyncIssue(
                                rel_file,
                                f"{m_prefix}.id",
                                "비어 있지 않은 문자열(<=100자)이어야 해요.",
                            )
                        )
                    else:
                        assert isinstance(mc_id, str)
                        mc_id_s = mc_id.strip()
                        if mc_id_s in misconception_ids:
                            errors.append(
                                SyncIssue(
                                    rel_file, f"{m_prefix}.id", f"중복된 오개념 id예요: {mc_id_s}"
                                )
                            )
                        else:
                            misconception_ids.add(mc_id_s)
                    if not _is_non_empty_str(mc_text):
                        errors.append(
                            SyncIssue(
                                rel_file, f"{m_prefix}.text", "비어 있지 않은 문자열이어야 해요."
                            )
                        )
                    if not isinstance(mc_cfg, dict):
                        errors.append(
                            SyncIssue(rel_file, f"{m_prefix}.config", "객체(mapping)여야 해요.")
                        )
                    elif parsed_type is not None and isinstance(raw_config, dict):
                        merged_cfg = {**raw_config, **mc_cfg}
                        _validate_schema(
                            parsed_type.validator,
                            merged_cfg,
                            rel_file=rel_file,
                            field_prefix=f"{m_prefix}.config",
                            errors=errors,
                        )
                        if _is_non_empty_str(mc_id, max_len=100) and _is_non_empty_str(mc_text):
                            misconceptions_list.append(
                                {
                                    "id": str(mc_id).strip(),
                                    "text": str(mc_text).strip(),
                                    "config": merged_cfg,
                                }
                            )

            raw_quizzes = fm.get("quizzes", [])
            if raw_quizzes is None:
                raw_quizzes = []
            parsed_quizzes: list[_ParsedQuiz] = []
            quiz_ids: set[str] = set()
            exp_concept_set = set(exp_concepts)
            if not isinstance(raw_quizzes, list):
                errors.append(SyncIssue(rel_file, "quizzes", "리스트여야 해요."))
            else:
                for q_idx, q in enumerate(raw_quizzes):
                    q_prefix = f"quizzes[{q_idx}]"
                    q_err_start = len(errors)
                    if not isinstance(q, dict):
                        errors.append(SyncIssue(rel_file, q_prefix, "객체여야 해요."))
                        continue

                    q_id = q.get("id")
                    if not _is_non_empty_str(q_id, max_len=100):
                        errors.append(
                            SyncIssue(
                                rel_file,
                                f"{q_prefix}.id",
                                "비어 있지 않은 문자열(<=100자)이어야 해요.",
                            )
                        )
                    else:
                        assert isinstance(q_id, str)
                        q_id_s = q_id.strip()
                        if q_id_s in quiz_ids:
                            errors.append(
                                SyncIssue(
                                    rel_file, f"{q_prefix}.id", f"중복된 퀴즈 id예요: {q_id_s}"
                                )
                            )
                        else:
                            quiz_ids.add(q_id_s)

                    q_kind = q.get("kind")
                    if q_kind not in VALID_QUESTION_KINDS:
                        errors.append(
                            SyncIssue(
                                rel_file, f"{q_prefix}.kind", "predict/choice/ox 중 하나여야 해요."
                            )
                        )

                    q_body = q.get("body")
                    if not _is_non_empty_str(q_body):
                        errors.append(
                            SyncIssue(
                                rel_file, f"{q_prefix}.body", "비어 있지 않은 문자열이어야 해요."
                            )
                        )

                    q_choices_raw = q.get("choices")
                    q_choices: list[str] | None = None
                    q_answer = q.get("answer")
                    if q_kind in (QuestionKind.PREDICT.value, QuestionKind.CHOICE.value):
                        if (
                            not isinstance(q_choices_raw, list)
                            or len(q_choices_raw) < 2
                            or not all(_is_non_empty_str(c) for c in q_choices_raw)
                        ):
                            errors.append(
                                SyncIssue(
                                    rel_file,
                                    f"{q_prefix}.choices",
                                    "2개 이상의 비어 있지 않은 문자열 리스트여야 해요.",
                                )
                            )
                        else:
                            q_choices = [str(c) for c in q_choices_raw]
                            if len(set(q_choices)) != len(q_choices):
                                errors.append(
                                    SyncIssue(
                                        rel_file,
                                        f"{q_prefix}.choices",
                                        "선택지에 중복된 항목이 없어야 해요.",
                                    )
                                )
                            if not isinstance(q_answer, str) or q_choices.count(q_answer) != 1:
                                errors.append(
                                    SyncIssue(
                                        rel_file,
                                        f"{q_prefix}.answer",
                                        (
                                            "선택지(choices) 중 정확히 한 번 등장하는 "
                                            "문자열이어야 해요."
                                        ),
                                    )
                                )
                    elif q_kind == QuestionKind.OX.value:
                        if q_choices_raw is not None:
                            if not isinstance(q_choices_raw, list) or not all(
                                _is_non_empty_str(c) for c in q_choices_raw
                            ):
                                errors.append(
                                    SyncIssue(
                                        rel_file,
                                        f"{q_prefix}.choices",
                                        "OX 문항의 choices는 생략하거나 문자열 리스트여야 해요.",
                                    )
                                )
                            else:
                                q_choices = [str(c) for c in q_choices_raw]
                        if not isinstance(q_answer, bool):
                            errors.append(
                                SyncIssue(
                                    rel_file,
                                    f"{q_prefix}.answer",
                                    "OX 문항의 answer는 true/false 불리언이어야 해요.",
                                )
                            )

                    q_hints_raw = q.get("hints")
                    q_hints: list[str] = []
                    if (
                        not isinstance(q_hints_raw, list)
                        or len(q_hints_raw) != 3
                        or not all(_is_non_empty_str(h) for h in q_hints_raw)
                    ):
                        errors.append(
                            SyncIssue(
                                rel_file,
                                f"{q_prefix}.hints",
                                "힌트 3단계(비어 있지 않은 문자열 3개)가 필요해요.",
                            )
                        )
                    else:
                        q_hints = [str(h).strip() for h in q_hints_raw]

                    q_explanation = q.get("explanation")
                    if not _is_non_empty_str(q_explanation):
                        errors.append(
                            SyncIssue(
                                rel_file,
                                f"{q_prefix}.explanation",
                                "비어 있지 않은 문자열이어야 해요.",
                            )
                        )

                    q_misconception = q.get("misconception")
                    if q_misconception is not None:
                        if not isinstance(q_misconception, str) or (
                            q_misconception.strip() not in misconception_ids
                        ):
                            errors.append(
                                SyncIssue(
                                    rel_file,
                                    f"{q_prefix}.misconception",
                                    f"실험 misconceptions에 없는 id예요: {q_misconception}",
                                )
                            )
                        else:
                            q_misconception = q_misconception.strip()

                    q_concepts_raw = q.get("concepts")
                    q_concepts: list[str]
                    if q_concepts_raw is None:
                        q_concepts = list(exp_concepts)
                    elif not isinstance(q_concepts_raw, list):
                        errors.append(
                            SyncIssue(
                                rel_file, f"{q_prefix}.concepts", "개념 slug 리스트여야 해요."
                            )
                        )
                        q_concepts = []
                    else:
                        q_concepts = []
                        seen_qc: set[str] = set()
                        for qc_idx, qc_slug in enumerate(q_concepts_raw):
                            if not isinstance(qc_slug, str) or qc_slug not in exp_concept_set:
                                errors.append(
                                    SyncIssue(
                                        rel_file,
                                        f"{q_prefix}.concepts[{qc_idx}]",
                                        f"실험 concepts의 부분집합이어야 해요: {qc_slug}",
                                    )
                                )
                                continue
                            if qc_slug not in seen_qc:
                                seen_qc.add(qc_slug)
                                q_concepts.append(qc_slug)

                    gb_ok = q.get("golden_bell_ok", False)
                    if not isinstance(gb_ok, bool):
                        errors.append(
                            SyncIssue(
                                rel_file,
                                f"{q_prefix}.golden_bell_ok",
                                "불리언(true/false)이어야 해요.",
                            )
                        )

                    if (
                        "verify" in q
                        and q["verify"] is not None
                        and not isinstance(q["verify"], dict)
                    ):
                        errors.append(
                            SyncIssue(rel_file, f"{q_prefix}.verify", "객체(mapping)여야 해요.")
                        )

                    if len(errors) == q_err_start:
                        parsed_quizzes.append(
                            _ParsedQuiz(
                                key=str(q_id).strip(),
                                kind=str(q_kind),
                                body=str(q_body).strip(),
                                choices=q_choices,
                                answer=q_answer,
                                hints=q_hints,
                                explanation=str(q_explanation).strip(),
                                misconception=q_misconception,
                                concepts=tuple(q_concepts),
                                golden_bell_ok=bool(gb_ok),
                            )
                        )

            if len(errors) == file_errors_start and config_valid:
                assert isinstance(slug, str)
                assert parsed_type is not None
                assert isinstance(raw_config, dict)
                parsed[slug] = _ParsedExperiment(
                    slug=slug,
                    building_slug=building_slug,
                    type_key=parsed_type.key,
                    title=str(title).strip(),
                    config=raw_config,
                    misconceptions=misconceptions_list,
                    is_flagship=bool(flagship),
                    difficulty=int(difficulty),
                    concepts=tuple(exp_concepts),
                    sources=sources_list,
                    content=body_text.strip(),
                    content_path=f"content/{rel_file}",
                    content_hash=hashlib.sha256(raw_bytes).hexdigest(),
                    status=str(status),
                    sort_order=sort_order,
                    quizzes=tuple(parsed_quizzes),
                )

    return parsed


def _concept_has_external_references(concept: Concept) -> list[str]:
    """Return relation names still referencing a retired content concept."""
    reasons: list[str] = []
    if ExperimentConcept.objects.filter(concept_id=concept.id).exists():
        reasons.append("experiment_concepts")
    if QuestionConcept.objects.filter(concept_id=concept.id).exists():
        reasons.append("question_concepts")
    if (
        ConceptPrerequisite.objects.filter(prerequisite_id=concept.id)
        .exclude(concept__origin=ConceptOrigin.CONTENT)
        .exists()
        or ConceptPrerequisite.objects.filter(concept_id=concept.id)
        .exclude(prerequisite__origin=ConceptOrigin.CONTENT)
        .exists()
    ):
        reasons.append("concept_prerequisites")

    # Dynamically check reverse relations from other apps (e.g., review_schedules, post_tags)
    # without importing apps that may not have models yet.
    ignored_models = {
        ConceptPrerequisite,
        ExperimentConcept,
        QuestionConcept,
    }
    for rel in Concept._meta.related_objects:
        related_model = rel.related_model
        if related_model in ignored_models:
            continue
        if related_model._meta.app_label == "labs" and related_model._meta.model_name in {
            "conceptsource",
            "video",
        }:
            continue
        accessor = rel.get_accessor_name()
        if not accessor:
            continue
        manager = getattr(concept, accessor, None)
        if manager is not None and hasattr(manager, "exists") and manager.exists():
            reasons.append(related_model._meta.model_name)

    return reasons


def sync_content(
    *,
    content_dir: str | Path | None = None,
    schemas_dir: str | Path | None = None,
    only: str | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> SyncReport:
    """Parse, validate, and transactionally sync content files into PostgreSQL.

    Rules (content/CLAUDE.md, 03-database.md §2~§4, D40, D53):
    - Collects all validation errors across the tree; if any exist, leaves DB untouched.
    - Updates by natural keys inside a single transaction + advisory lock to preserve PKs.
    - Only rewrites experiments whose `content_hash` (or status/path) changed, unless `force=True`.
    - Demotes experiments whose files disappeared to `status=draft` (and marks content
      quizzes unverified).
    - Fails and rolls back (`status="conflict"`) when deleting a content quiz that has
      `quiz_attempts`.
    - Never modifies `ai_generated` questions or `collected` concepts (except promoting
      same-slug concepts to `origin=content` so content takes precedence).
    - Invalidates the shared public GET cache via `transaction.on_commit(invalidate)`
      on real commits.
    """
    resolved_content_dir = Path(content_dir or settings.CONTENT_ROOT)
    resolved_schemas_dir = Path(schemas_dir or settings.EXPERIMENT_TYPE_SCHEMAS_DIR)
    if not resolved_content_dir.is_dir():
        raise SyncUsageError(f"콘텐츠 디렉터리를 찾을 수 없어요: {resolved_content_dir}")
    if not resolved_schemas_dir.is_dir():
        raise SyncUsageError(f"실험 타입 스키마 디렉터리를 찾을 수 없어요: {resolved_schemas_dir}")
    if only is not None and not _validate_slug(only, max_len=64):
        raise SyncUsageError(f"유효하지 않은 건물 slug예요: {only}")

    errors: list[SyncIssue] = []
    buildings = _parse_buildings(resolved_content_dir, errors)
    if only is not None and buildings and only not in buildings:
        raise SyncUsageError(f"`_buildings.yaml`에 없는 건물 slug예요: {only}")

    exp_types = _parse_experiment_types(resolved_schemas_dir, errors)
    concepts = _parse_concepts(resolved_content_dir, buildings, errors)
    experiments = _parse_experiments(
        resolved_content_dir, buildings, exp_types, concepts, only, errors
    )

    report = SyncReport(
        status="invalid" if errors else "ok",
        dry_run=dry_run,
        only=only,
        force=force,
        errors=errors,
    )
    if errors:
        return report

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [SYNC_ADVISORY_LOCK_KEY])

        # 1. Buildings (upsert by slug, never delete)
        existing_buildings = {b.slug: b for b in Building.objects.all()}
        building_objs: dict[str, Building] = dict(existing_buildings)
        for slug, pb in buildings.items():
            current = existing_buildings.get(slug)
            if current is None:
                obj = Building.objects.create(
                    slug=pb.slug,
                    kind=pb.kind,
                    name=pb.name,
                    status=pb.status,
                    map_slot=pb.map_slot,
                    theme=pb.theme,
                    module_key=pb.module_key,
                    color=pb.color,
                    sort_order=pb.sort_order,
                )
                building_objs[slug] = obj
                report.buildings_created += 1
            else:
                changed = (
                    current.kind != pb.kind
                    or current.name != pb.name
                    or current.status != pb.status
                    or current.map_slot != pb.map_slot
                    or current.theme != pb.theme
                    or current.module_key != pb.module_key
                    or current.color != pb.color
                    or current.sort_order != pb.sort_order
                )
                if changed:
                    current.kind = pb.kind
                    current.name = pb.name
                    current.status = pb.status
                    current.map_slot = pb.map_slot
                    current.theme = pb.theme
                    current.module_key = pb.module_key
                    current.color = pb.color
                    current.sort_order = pb.sort_order
                    current.save()
                    report.buildings_updated += 1

        # 2. ExperimentTypes (upsert by key, bump version when config_schema changes)
        existing_types = {t.key: t for t in ExperimentType.objects.all()}
        type_objs: dict[str, ExperimentType] = dict(existing_types)
        for key, pt in exp_types.items():
            current_type = existing_types.get(key)
            if current_type is None:
                obj = ExperimentType.objects.create(
                    key=pt.key,
                    name=pt.name,
                    config_schema=pt.config_schema,
                    version=1,
                )
                type_objs[key] = obj
                report.types_created += 1
            else:
                schema_changed = _canonical_json(current_type.config_schema) != _canonical_json(
                    pt.config_schema
                )
                if schema_changed or current_type.name != pt.name:
                    current_type.name = pt.name
                    if schema_changed:
                        current_type.config_schema = pt.config_schema
                        current_type.version += 1
                    current_type.save()
                    report.types_updated += 1

        # 3. Concepts (origin=content only; same-slug content takes precedence over collected)
        # When `only` is given, sync `only` concepts plus any referenced prerequisites.
        if only is None:
            concepts_to_sync = list(concepts.values())
        else:
            needed_slugs: set[str] = {c.slug for c in concepts.values() if c.building_slug == only}
            for exp in experiments.values():
                needed_slugs.update(exp.concepts)
            # Include transitive prerequisites so FK links never fail.
            stack = list(needed_slugs)
            while stack:
                cur_slug = stack.pop()
                pc_obj = concepts.get(cur_slug)
                if pc_obj is None:
                    continue
                for pre in pc_obj.prerequisites:
                    if pre not in needed_slugs:
                        needed_slugs.add(pre)
                        stack.append(pre)
            concepts_to_sync = [concepts[s] for s in sorted(needed_slugs) if s in concepts]

        existing_concepts = {c.slug: c for c in Concept.objects.select_related("building").all()}
        concept_objs: dict[str, Concept] = dict(existing_concepts)
        for pc in concepts_to_sync:
            bldg = building_objs[pc.building_slug]
            current_c = existing_concepts.get(pc.slug)
            if current_c is None:
                obj = Concept.objects.create(
                    slug=pc.slug,
                    name=pc.name,
                    summary=pc.summary or "",
                    building=bldg,
                    origin=ConceptOrigin.CONTENT,
                )
                concept_objs[pc.slug] = obj
                report.concepts_created += 1
            else:
                new_summary = (
                    pc.summary if pc.summary is not None and pc.summary != "" else current_c.summary
                )
                changed = (
                    current_c.name != pc.name
                    or current_c.building_id != bldg.id
                    or current_c.origin != ConceptOrigin.CONTENT
                    or current_c.summary != new_summary
                )
                if changed:
                    current_c.name = pc.name
                    current_c.building = bldg
                    current_c.origin = ConceptOrigin.CONTENT
                    current_c.summary = new_summary
                    current_c.save()
                    report.concepts_updated += 1

        # 3b. Sync ConceptPrerequisite links for synced content concepts
        for pc in concepts_to_sync:
            c_obj = concept_objs[pc.slug]
            desired_prereq_ids = {concept_objs[p].id for p in pc.prerequisites}
            current_links = list(ConceptPrerequisite.objects.filter(concept=c_obj))
            current_prereq_ids = {link.prerequisite_id for link in current_links}
            to_add = desired_prereq_ids - current_prereq_ids
            to_remove = current_prereq_ids - desired_prereq_ids
            if to_remove:
                ConceptPrerequisite.objects.filter(
                    concept=c_obj, prerequisite_id__in=to_remove
                ).delete()
                report.concept_prerequisites_changed += len(to_remove)
            if to_add:
                ConceptPrerequisite.objects.bulk_create(
                    [
                        ConceptPrerequisite(concept=c_obj, prerequisite_id=pid)
                        for pid in sorted(to_add)
                    ]
                )
                report.concept_prerequisites_changed += len(to_add)

        # 4. Experiments, ExperimentConcept, Question(source=content), QuestionConcept
        existing_exp_qs = Experiment.objects.select_related("building", "type")
        if only is not None:
            existing_exp_qs = existing_exp_qs.filter(building__slug=only)
        existing_exps = {e.slug: e for e in existing_exp_qs}

        conflict_errors: list[SyncIssue] = []
        for slug, pe in experiments.items():
            current_exp = existing_exps.get(slug)
            if (
                current_exp is not None
                and not force
                and current_exp.content_hash == pe.content_hash
                and current_exp.status == pe.status
                and current_exp.content_path == pe.content_path
            ):
                report.experiments_skipped += 1
                continue

            bldg = building_objs[pe.building_slug]
            exp_type = type_objs[pe.type_key]
            if current_exp is None:
                exp_obj = Experiment.objects.create(
                    slug=pe.slug,
                    building=bldg,
                    type=exp_type,
                    title=pe.title,
                    config=pe.config,
                    misconceptions=pe.misconceptions,
                    is_flagship=pe.is_flagship,
                    difficulty=pe.difficulty,
                    content=pe.content,
                    sources=pe.sources,
                    content_path=pe.content_path,
                    content_hash=pe.content_hash,
                    status=pe.status,
                    sort_order=pe.sort_order,
                )
                report.experiments_created += 1
                report.changed_experiments.append(pe.slug)
            else:
                exp_obj = current_exp
                exp_obj.building = bldg
                exp_obj.type = exp_type
                exp_obj.title = pe.title
                exp_obj.config = pe.config
                exp_obj.misconceptions = pe.misconceptions
                exp_obj.is_flagship = pe.is_flagship
                exp_obj.difficulty = pe.difficulty
                exp_obj.content = pe.content
                exp_obj.sources = pe.sources
                exp_obj.content_path = pe.content_path
                exp_obj.content_hash = pe.content_hash
                exp_obj.status = pe.status
                exp_obj.sort_order = pe.sort_order
                exp_obj.save()
                report.experiments_updated += 1
                report.changed_experiments.append(pe.slug)

            # ExperimentConcept sync
            desired_ec_ids = {concept_objs[cs].id for cs in pe.concepts}
            current_ec_ids = set(
                ExperimentConcept.objects.filter(experiment=exp_obj).values_list(
                    "concept_id", flat=True
                )
            )
            ec_to_remove = current_ec_ids - desired_ec_ids
            ec_to_add = desired_ec_ids - current_ec_ids
            if ec_to_remove:
                ExperimentConcept.objects.filter(
                    experiment=exp_obj, concept_id__in=ec_to_remove
                ).delete()
            if ec_to_add:
                ExperimentConcept.objects.bulk_create(
                    [
                        ExperimentConcept(experiment=exp_obj, concept_id=cid)
                        for cid in sorted(ec_to_add)
                    ]
                )

            # Question(source=content) sync — never touch ai_generated questions
            existing_qs = {
                q.key: q
                for q in Question.objects.filter(experiment=exp_obj, source=QuestionSource.CONTENT)
            }
            parsed_q_keys = {pq.key for pq in pe.quizzes}
            verified_flag = pe.status == ExperimentStatus.PUBLISHED

            for pq in pe.quizzes:
                existing_q = existing_qs.get(pq.key)
                if existing_q is None:
                    q_obj = Question.objects.create(
                        experiment=exp_obj,
                        key=pq.key,
                        kind=pq.kind,
                        body=pq.body,
                        choices=pq.choices,
                        answer=pq.answer,
                        hints=pq.hints,
                        explanation=pq.explanation,
                        misconception=pq.misconception,
                        source=QuestionSource.CONTENT,
                        verified=verified_flag,
                        golden_bell_ok=pq.golden_bell_ok,
                    )
                    report.questions_created += 1
                else:
                    q_obj = existing_q
                    q_changed = (
                        q_obj.kind != pq.kind
                        or q_obj.body != pq.body
                        or q_obj.choices != pq.choices
                        or q_obj.answer != pq.answer
                        or q_obj.hints != pq.hints
                        or q_obj.explanation != pq.explanation
                        or q_obj.misconception != pq.misconception
                        or q_obj.verified != verified_flag
                        or q_obj.golden_bell_ok != pq.golden_bell_ok
                    )
                    if q_changed:
                        q_obj.kind = pq.kind
                        q_obj.body = pq.body
                        q_obj.choices = pq.choices
                        q_obj.answer = pq.answer
                        q_obj.hints = pq.hints
                        q_obj.explanation = pq.explanation
                        q_obj.misconception = pq.misconception
                        q_obj.verified = verified_flag
                        q_obj.golden_bell_ok = pq.golden_bell_ok
                        q_obj.save()
                        report.questions_updated += 1

                desired_qc_ids = {concept_objs[cs].id for cs in pq.concepts}
                current_qc_ids = set(
                    QuestionConcept.objects.filter(question=q_obj).values_list(
                        "concept_id", flat=True
                    )
                )
                qc_to_remove = current_qc_ids - desired_qc_ids
                qc_to_add = desired_qc_ids - current_qc_ids
                if qc_to_remove:
                    QuestionConcept.objects.filter(
                        question=q_obj, concept_id__in=qc_to_remove
                    ).delete()
                if qc_to_add:
                    QuestionConcept.objects.bulk_create(
                        [
                            QuestionConcept(question=q_obj, concept_id=cid)
                            for cid in sorted(qc_to_add)
                        ]
                    )

            # Check removed content questions for quiz_attempts conflict
            for removed_key, removed_q in sorted(existing_qs.items()):
                if removed_key in parsed_q_keys:
                    continue
                if QuizAttempt.objects.filter(question_id=removed_q.id).exists():
                    conflict_errors.append(
                        SyncIssue(
                            pe.content_path,
                            f"quizzes.{removed_key}",
                            "풀이 기록(quiz_attempts)이 있는 퀴즈는 삭제할 수 없어요.",
                        )
                    )
                else:
                    removed_q.delete()
                    report.questions_deleted += 1

        # 5. Demote missing experiments to draft
        for slug, existing_exp in sorted(existing_exps.items()):
            if slug in experiments:
                continue
            if existing_exp.status != ExperimentStatus.DRAFT:
                existing_exp.status = ExperimentStatus.DRAFT
                existing_exp.save(update_fields=["status", "updated_at"])
                Question.objects.filter(
                    experiment=existing_exp,
                    source=QuestionSource.CONTENT,
                    verified=True,
                ).update(verified=False)
                report.experiments_demoted += 1
                report.changed_experiments.append(slug)

        # 6. Retire missing origin=content concepts (preserve collected sources & external refs)
        retire_qs = Concept.objects.filter(origin=ConceptOrigin.CONTENT)
        if only is not None:
            retire_qs = retire_qs.filter(building__slug=only)
        for db_concept in retire_qs.order_by("slug"):
            if db_concept.slug in concepts:
                continue
            bldg_label = db_concept.building.slug if db_concept.building else "_root"
            if ConceptSource.objects.filter(concept_id=db_concept.id).exists():
                db_concept.origin = ConceptOrigin.COLLECTED
                db_concept.save(update_fields=["origin", "updated_at"])
                report.concepts_updated += 1
                report.warnings.append(
                    SyncIssue(
                        f"{bldg_label}/_concepts.yaml",
                        f"concepts.{db_concept.slug}",
                        (
                            "파일에서 빠졌지만 수집 출처(ConceptSource)가 있어 "
                            "origin=collected로 되돌렸어요."
                        ),
                    )
                )
                continue
            refs = _concept_has_external_references(db_concept)
            if refs:
                report.warnings.append(
                    SyncIssue(
                        f"{bldg_label}/_concepts.yaml",
                        f"concepts.{db_concept.slug}",
                        (
                            f"파일에서 빠졌지만 참조({', '.join(refs)})가 있어 "
                            "삭제하지 않고 유지했어요."
                        ),
                    )
                )
            else:
                db_concept.delete()
                report.concepts_deleted += 1

        if conflict_errors:
            report.status = "conflict"
            report.errors = conflict_errors
            transaction.set_rollback(True)
            return report

        if dry_run:
            transaction.set_rollback(True)
            return report

        # Invalidate public GET response cache only after DB commit succeeds (D54, D62).
        transaction.on_commit(invalidate)

    return report


# ---------------------------------------------------------------------------
# Redis status & DLQ helpers for /api/v1/admin/content/sync (A3, D56)
# ---------------------------------------------------------------------------


def content_sync_last_key() -> str:
    return rkey("content", "sync", "last")


def content_sync_pending_key() -> str:
    return rkey("content", "sync", "pending")


def content_sync_dlq_key() -> str:
    return rkey("dlq", CONTENT_SYNC_TASK_NAME)


def mark_sync_pending(task_id: str) -> None:
    try:
        client = get_redis()
        now_ts = time.time()
        pipe = client.pipeline()
        pipe.zremrangebyscore(content_sync_pending_key(), "-inf", now_ts - SYNC_PENDING_STALE_SEC)
        pipe.zadd(content_sync_pending_key(), {task_id: now_ts})
        pipe.expire(content_sync_pending_key(), SYNC_PENDING_STALE_SEC * 2)
        pipe.execute()
    except (RedisError, OSError):
        logger.warning("Failed to record pending content sync task_id=%s", task_id)


def clear_sync_pending(task_id: str) -> None:
    try:
        get_redis().zrem(content_sync_pending_key(), task_id)
    except (RedisError, OSError):
        logger.warning("Failed to clear pending content sync task_id=%s", task_id)


def record_sync_last_result(
    *,
    message_id: str,
    report: SyncReport,
    requested_by: str | None = None,
) -> dict[str, str]:
    """Store the fixed 9-field string hash in Redis `content:sync:last` (03-database.md)."""
    fields: dict[str, str] = {
        "message_id": str(message_id),
        "status": str(report.status),
        "finished_at": utc_now().isoformat(),
        "only": report.only or "",
        "force": "true" if report.force else "false",
        "requested_by": requested_by or "",
        "total_changes": str(report.total_changes),
        "warnings": str(len(report.warnings)),
        "errors": str(len(report.errors)),
    }
    get_redis().hset(content_sync_last_key(), mapping=fields)
    return fields


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def get_content_sync_status() -> dict[str, Any]:
    """Read pending count, `content:sync:last`, and recent DLQ failures for A3."""
    client = get_redis()
    now_ts = time.time()
    pipe = client.pipeline()
    pipe.zremrangebyscore(content_sync_pending_key(), "-inf", now_ts - SYNC_PENDING_STALE_SEC)
    pipe.zcard(content_sync_pending_key())
    pipe.hgetall(content_sync_last_key())
    pipe.lrange(content_sync_dlq_key(), 0, 9)
    _removed, pending_count, raw_last, raw_dlq = pipe.execute()

    last_result: dict[str, Any] | None = None
    if raw_last and raw_last.get("message_id"):
        status_val = raw_last.get("status", "ok")
        if status_val not in ("ok", "invalid", "conflict"):
            status_val = "invalid"
        last_result = {
            "message_id": str(raw_last.get("message_id", "")),
            "status": status_val,
            "finished_at": str(raw_last.get("finished_at", "")),
            "only": raw_last.get("only") or None,
            "force": str(raw_last.get("force", "")).lower() in ("true", "1"),
            "requested_by": raw_last.get("requested_by") or None,
            "total_changes": _safe_int(raw_last.get("total_changes"), 0),
            "warnings": _safe_int(raw_last.get("warnings"), 0),
            "errors": _safe_int(raw_last.get("errors"), 0),
        }

    recent_failures: list[dict[str, Any]] = []
    for raw_entry in raw_dlq or []:
        try:
            entry = json.loads(raw_entry)
        except (TypeError, ValueError):
            continue
        if not isinstance(entry, dict):
            continue
        payload = entry.get("payload") if isinstance(entry.get("payload"), dict) else {}
        recent_failures.append(
            {
                "message_id": str(payload.get("message_id") or entry.get("trace_id") or ""),
                "reason": str(entry.get("error") or "unknown error"),
                "failed_at": str(entry.get("recorded_at") or ""),
                "only": payload.get("only") or None,
                "requested_by": payload.get("requested_by") or None,
            }
        )

    return {
        "pending": max(0, int(pending_count or 0)),
        "last_result": last_result,
        "recent_failures": recent_failures,
    }

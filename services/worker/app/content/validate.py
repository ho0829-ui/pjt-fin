"""Parse and validate the whole content tree, collecting every issue before any DB access.

A file with any error contributes nothing to the bundle; the caller refuses to touch the
DB when `Issues.errors` is non-empty. Messages never echo answers or body text.
"""

import hashlib
import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from jsonschema.protocols import Validator
from jsonschema.validators import validator_for

from app.content import paths
from app.content.loader import (
    ContentYAMLError,
    json_incompatible_path,
    load_yaml,
    nul_path,
    split_front_matter,
)
from app.content.spec import (
    DEFAULT_SORT_ORDER,
    EXPERIMENT_TYPE_NAMES,
    FLAGSHIP_SORT_ORDER,
    SLUG_PATTERN,
    BuildingSpec,
    ConceptSpec,
    ContentBundle,
    ExperimentSpec,
    ExperimentTypeSpec,
    Issues,
    QuizSpec,
    SourceSpec,
)

_SLUG_RE = re.compile(SLUG_PATTERN)
_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_IDENT_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_URL_RE = re.compile(r"^https?://\S+$")
_H2_RE = re.compile(r"^##[ \t]+\S", re.MULTILINE)
_MAX_MESSAGE = 200

BUILDING_KINDS = ("lab", "facility")
BUILDING_STATUSES = ("open", "construction", "planned")
EXPERIMENT_STATUSES = ("draft", "published")
QUIZ_KINDS = ("predict", "choice", "ox")
AI_QUESTION_KEY_PREFIX = "ai-"
MAX_SORT_ORDER = 100000  # experiments and buildings (fits INTEGER with room to spare)

_EXPERIMENT_REQUIRED = (
    "slug",
    "building",
    "title",
    "type",
    "flagship",
    "difficulty",
    "concepts",
    "status",
    "config",
)
_EXPERIMENT_OPTIONAL = ("sources", "misconceptions", "quizzes", "sort_order")
_QUIZ_REQUIRED = ("id", "kind", "body", "answer", "hints", "explanation")
_QUIZ_OPTIONAL = ("choices", "misconception", "verify", "golden_bell_ok", "concepts")
_BUILDING_REQUIRED = ("slug", "kind", "name", "status", "map_slot", "color", "sort_order")
_BUILDING_OPTIONAL = ("theme", "module_key")


def _short(message: str) -> str:
    return message if len(message) <= _MAX_MESSAGE else message[: _MAX_MESSAGE - 1] + "…"


class _Reader:
    """Typed access to one YAML mapping; records issues instead of raising.

    A getter returns None when the key is absent (``check_keys`` reports missing required
    keys once) or when the value is invalid (the issue is recorded).
    """

    def __init__(self, issues: Issues, path: str, prefix: str, data: dict[str, Any]) -> None:
        self.issues = issues
        self.path = path
        self.prefix = prefix
        self.data = data

    def field(self, key: str) -> str:
        return f"{self.prefix}.{key}" if self.prefix else key

    def err(self, key: str, message: str) -> None:
        self.issues.error(self.path, self.field(key), message)

    def warn(self, key: str, message: str) -> None:
        self.issues.warn(self.path, self.field(key), message)

    def check_keys(self, required: Iterable[str], optional: Iterable[str] = ()) -> None:
        required = tuple(required)
        allowed = set(required) | set(optional)
        for key in self.data:
            if key not in allowed:
                self.err(str(key), "모르는 필드입니다 (오타인지 확인하세요)")
        for key in required:
            if key not in self.data:
                self.err(key, "필수 필드가 없습니다")

    def _value(self, key: str, *, nullable: bool) -> tuple[bool, Any]:
        if key not in self.data:
            return False, None
        value = self.data[key]
        if value is None:
            if not nullable:
                self.err(key, "값이 비어 있습니다")
            return False, None
        return True, value

    def str_(
        self,
        key: str,
        *,
        nullable: bool = False,
        max_len: int | None = None,
        pattern: re.Pattern[str] | None = None,
        hint: str = "형식이 맞지 않습니다",
    ) -> str | None:
        present, value = self._value(key, nullable=nullable)
        if not present:
            return None
        if not isinstance(value, str):
            self.err(key, "문자열이어야 합니다")
            return None
        if not value.strip():
            self.err(key, "빈 문자열입니다")
            return None
        if max_len is not None and len(value) > max_len:
            self.err(key, f"{max_len}자를 넘습니다")
            return None
        if pattern is not None and not pattern.fullmatch(value):
            self.err(key, hint)
            return None
        return value

    def enum_(self, key: str, allowed: tuple[str, ...]) -> str | None:
        value = self.str_(key)
        if value is not None and value not in allowed:
            self.err(key, f"{' | '.join(allowed)} 중 하나여야 합니다")
            return None
        return value

    def int_(self, key: str, *, min_: int | None = None, max_: int | None = None) -> int | None:
        present, value = self._value(key, nullable=False)
        if not present:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            self.err(key, "정수여야 합니다")
            return None
        if (min_ is not None and value < min_) or (max_ is not None and value > max_):
            lo = "" if min_ is None else str(min_)
            hi = "" if max_ is None else str(max_)
            self.err(key, f"범위({lo}~{hi})를 벗어났습니다")
            return None
        return value

    def bool_(self, key: str) -> bool | None:
        present, value = self._value(key, nullable=False)
        if not present:
            return None
        if not isinstance(value, bool):
            self.err(key, "true/false여야 합니다")
            return None
        return value

    def list_(self, key: str) -> list[Any] | None:
        present, value = self._value(key, nullable=False)
        if not present:
            return None
        if not isinstance(value, list):
            self.err(key, "리스트여야 합니다")
            return None
        return value

    def dict_(self, key: str) -> dict[str, Any] | None:
        present, value = self._value(key, nullable=False)
        if not present:
            return None
        if not isinstance(value, dict):
            self.err(key, "매핑이어야 합니다")
            return None
        return value

    def str_list(self, key: str, *, unique: bool = True) -> list[str] | None:
        items = self.list_(key)
        if items is None:
            return None
        result: list[str] = []
        ok = True
        seen: set[str] = set()
        for i, item in enumerate(items):
            if not isinstance(item, str) or not item.strip():
                self.err(f"{key}[{i}]", "비어 있지 않은 문자열이어야 합니다")
                ok = False
                continue
            if unique and item in seen:
                self.err(f"{key}[{i}]", "중복된 값입니다")
                ok = False
                continue
            seen.add(item)
            result.append(item)
        return result if ok else None


def _format_location(location: Iterable[Any]) -> str:
    out = ""
    for part in location:
        out += f"[{part}]" if isinstance(part, int) else f".{part}"
    return out


def _schema_errors(
    validator: Validator,
    instance: Any,
    field_prefix: str,
    path: str,
    issues: Issues,
    *,
    skip: frozenset[tuple[tuple[Any, ...], str]] = frozenset(),
    label: str = "",
) -> frozenset[tuple[tuple[Any, ...], str]]:
    """Validate against a type schema; record errors not already in `skip`."""
    found: set[tuple[tuple[Any, ...], str]] = set()
    errors = sorted(
        validator.iter_errors(instance),
        key=lambda e: ([str(p) for p in e.absolute_path], e.message),
    )
    for error in errors:
        location = tuple(error.absolute_path)
        signature = (location, error.message)
        found.add(signature)
        if signature in skip:
            continue
        message = _short(error.message)
        issues.error(path, field_prefix + _format_location(location), label + message)
    return frozenset(found)


# ---------------------------------------------------------------------------
# experiment types (docs/openapi/schemas/experiment-types/*.json)


def _schema_display(root: Path, schema_dir: Path, name: str) -> str:
    try:
        return (schema_dir / name).relative_to(root.parent).as_posix()
    except ValueError:
        return f"{schema_dir.name}/{name}"


def load_types(
    root: Path, schema_dir: Path, bundle: ContentBundle, issues: Issues
) -> dict[str, Validator]:
    validators: dict[str, Validator] = {}
    for entry in paths.list_dir(schema_dir):
        if entry.name.startswith((".", "_")) or not entry.name.endswith(".json"):
            continue
        disp = _schema_display(root, schema_dir, entry.name)
        key = entry.name.removesuffix(".json")
        if not _IDENT_RE.fullmatch(key) or len(key) > 64:
            issues.error(disp, "", "파일 이름(타입 key)은 소문자·숫자·_ 64자 이내여야 합니다")
            continue
        try:
            raw = paths.read_bytes_under(schema_dir, entry.path)
            schema = json.loads(paths.decode_utf8(raw))
        except paths.UnsafeFileError as exc:
            issues.error(disp, "", str(exc))
            continue
        except json.JSONDecodeError as exc:
            issues.error(disp, "", f"JSON 오류 (줄 {exc.lineno}, 열 {exc.colno})")
            continue
        if not isinstance(schema, dict):
            issues.error(disp, "", "JSON Schema 객체여야 합니다")
            continue
        bad = nul_path(schema)
        if bad is not None:
            issues.error(disp, bad, "NUL 문자(\\u0000)는 쓸 수 없습니다")
            continue
        cls = validator_for(schema, default=Draft202012Validator)
        try:
            cls.check_schema(schema)
        except SchemaError as exc:
            issues.error(disp, "", _short(f"JSON Schema가 올바르지 않습니다: {exc.message}"))
            continue
        title = schema.get("title")
        name = EXPERIMENT_TYPE_NAMES.get(key) or (title if isinstance(title, str) else key)
        bundle.types[key] = ExperimentTypeSpec(
            key=key, name=name[:100], config_schema=schema, path=disp
        )
        validators[key] = cls(schema)
    if not bundle.types and not issues.errors:
        issues.error(
            _schema_display(root, schema_dir, ""), "", "실험 타입 스키마(*.json)가 없습니다"
        )
    return validators


# ---------------------------------------------------------------------------
# buildings (content/_buildings.yaml)


def _read_yaml_file(root: Path, path: Path, disp: str, issues: Issues) -> tuple[bool, Any]:
    try:
        text = paths.decode_utf8(paths.read_bytes_under(root, path))
        return True, load_yaml(text)
    except (paths.UnsafeFileError, ContentYAMLError) as exc:
        issues.error(disp, "", str(exc))
        return False, None


def load_buildings(root: Path, bundle: ContentBundle, issues: Issues) -> set[str]:
    """Load buildings; return every syntactically valid slug (even of invalid entries)."""
    disp = paths.display_path(root, root / paths.BUILDINGS_FILE)
    known: set[str] = set()
    ok, data = _read_yaml_file(root, root / paths.BUILDINGS_FILE, disp, issues)
    if not ok:
        return known
    if not isinstance(data, dict):
        issues.error(disp, "", "최상위는 `buildings:` 매핑이어야 합니다")
        return known
    top = _Reader(issues, disp, "", data)
    top.check_keys(required=("buildings",))
    entries = top.list_("buildings")
    if entries is None:
        return known
    first_seen: dict[tuple[str, Any], int] = {}
    for i, item in enumerate(entries):
        prefix = f"buildings[{i}]"
        if not isinstance(item, dict):
            issues.error(disp, prefix, "매핑이어야 합니다")
            continue
        before = len(issues.errors)
        r = _Reader(issues, disp, prefix, item)
        r.check_keys(_BUILDING_REQUIRED, _BUILDING_OPTIONAL)
        slug = r.str_("slug", max_len=64, pattern=_SLUG_RE, hint="소문자·숫자·- (kebab-case)")
        if slug is not None:
            known.add(slug)
        kind = r.enum_("kind", BUILDING_KINDS)
        name = r.str_("name", max_len=100)
        status = r.enum_("status", BUILDING_STATUSES)
        map_slot = r.str_("map_slot", max_len=32, pattern=_SLUG_RE, hint="예: lab-1, facility-1")
        theme = r.str_("theme", nullable=True, max_len=64, pattern=_IDENT_RE, hint="snake_case")
        module_key = r.str_(
            "module_key", nullable=True, max_len=64, pattern=_IDENT_RE, hint="snake_case"
        )
        color = r.str_("color", pattern=_COLOR_RE, hint="#RRGGBB 형식이어야 합니다")
        sort_order = r.int_("sort_order", min_=0, max_=MAX_SORT_ORDER)
        if kind == "lab" and item.get("module_key") is not None:
            r.err("module_key", "연구동(lab)은 module_key를 쓰지 않습니다")
        if kind == "facility" and item.get("theme") is not None:
            r.err("theme", "시설(facility)은 theme을 쓰지 않습니다")
        if kind == "facility" and item.get("module_key") is None:
            r.err("module_key", "시설(facility)은 module_key가 필요합니다")
        for key, value in (("slug", slug), ("map_slot", map_slot), ("sort_order", sort_order)):
            if value is None:
                continue
            if (key, value) in first_seen:
                r.err(key, f"buildings[{first_seen[(key, value)]}]와 값이 겹칩니다")
            else:
                first_seen[(key, value)] = i
        if len(issues.errors) == before:
            assert slug and kind and name and status and map_slot and color
            assert sort_order is not None
            bundle.buildings[slug] = BuildingSpec(
                slug=slug,
                kind=kind,
                name=name,
                status=status,
                map_slot=map_slot,
                theme=theme,
                module_key=module_key,
                color=color,
                sort_order=sort_order,
            )
    return known


# ---------------------------------------------------------------------------
# concepts (content/<building>/_concepts.yaml)


def load_concepts(
    root: Path,
    building: str,
    path: Path,
    bundle: ContentBundle,
    declared: dict[str, str],
    issues: Issues,
) -> None:
    """Load one concepts file. `declared` maps every valid slug seen so far → file path."""
    disp = paths.display_path(root, path)
    ok, data = _read_yaml_file(root, path, disp, issues)
    if not ok:
        return
    if data is None:
        data = []
    if not isinstance(data, list):
        issues.error(disp, "", "개념 목록(리스트)이어야 합니다")
        return
    for i, item in enumerate(data):
        prefix = f"[{i}]"
        if not isinstance(item, dict):
            issues.error(disp, prefix, "매핑이어야 합니다")
            continue
        before = len(issues.errors)
        r = _Reader(issues, disp, prefix, item)
        r.check_keys(("slug", "name"), ("prerequisites",))
        slug = r.str_("slug", max_len=100, pattern=_SLUG_RE, hint="소문자·숫자·- (kebab-case)")
        name = r.str_("name", max_len=100)
        prerequisites = r.str_list("prerequisites") if "prerequisites" in item else []
        if slug is not None:
            if slug in declared:
                r.err("slug", f"slug가 중복되었습니다 (이미 {declared[slug]})")
            else:
                declared[slug] = disp
        if len(issues.errors) == before:
            assert slug and name and prerequisites is not None
            bundle.concepts[slug] = ConceptSpec(
                slug=slug,
                name=name,
                building=building,
                prerequisites=tuple(prerequisites),
                path=disp,
                field=prefix,
            )


def _find_cycles(graph: dict[str, tuple[str, ...]]) -> list[list[str]]:
    """Iterative DFS (no recursion limit on hostile input); each cycle reported once."""
    white, gray, black = 0, 1, 2
    color = dict.fromkeys(graph, white)
    cycles: list[list[str]] = []
    seen: set[tuple[str, ...]] = set()
    for start in sorted(graph):
        if color[start] != white:
            continue
        color[start] = gray
        path = [start]
        stack = [iter(sorted(graph[start]))]
        while stack:
            nxt = next(stack[-1], None)
            if nxt is None:
                color[path.pop()] = black
                stack.pop()
                continue
            if nxt not in graph:
                continue
            if color[nxt] == gray:
                cycle = path[path.index(nxt) :]
                pivot = cycle.index(min(cycle))
                canonical = tuple(cycle[pivot:] + cycle[:pivot])
                if canonical not in seen:
                    seen.add(canonical)
                    cycles.append([*canonical, canonical[0]])
            elif color[nxt] == white:
                color[nxt] = gray
                path.append(nxt)
                stack.append(iter(sorted(graph[nxt])))
    return cycles


def check_concept_graph(bundle: ContentBundle, declared: dict[str, str], issues: Issues) -> None:
    for concept in bundle.concepts.values():
        for j, prereq in enumerate(concept.prerequisites):
            if prereq not in declared:
                issues.error(
                    concept.path,
                    f"{concept.field}.prerequisites[{j}]",
                    f"없는 개념입니다: {prereq}",
                )
    graph = {slug: c.prerequisites for slug, c in bundle.concepts.items()}
    for cycle in _find_cycles(graph):
        head = bundle.concepts[cycle[0]]
        issues.error(
            head.path,
            f"{head.field}.prerequisites",
            "선행 개념이 순환합니다: " + " → ".join(cycle),
        )


# ---------------------------------------------------------------------------
# experiments (content/<building>/<slug>.md)


def _merged_check(
    validator: Validator | None,
    base: dict[str, Any] | None,
    override: dict[str, Any] | None,
    field_prefix: str,
    path: str,
    issues: Issues,
    base_errors: frozenset[tuple[tuple[Any, ...], str]],
) -> dict[str, Any] | None:
    """Shallow-merge an override onto the base config and validate the result."""
    if base is None or override is None:
        return None
    merged = {**base, **override}
    if validator is not None:
        _schema_errors(
            validator, merged, field_prefix, path, issues, skip=base_errors, label="병합 결과: "
        )
    return merged


def _parse_sources(r: _Reader) -> list[SourceSpec]:
    sources: list[SourceSpec] = []
    for i, item in enumerate(r.list_("sources") or []):
        prefix = f"sources[{i}]"
        if not isinstance(item, dict):
            r.err(prefix, "매핑이어야 합니다")
            continue
        sr = _Reader(r.issues, r.path, prefix, item)
        sr.check_keys(("title", "url", "license"))
        title = sr.str_("title", max_len=300)
        url = sr.str_("url", max_len=2000, pattern=_URL_RE, hint="http(s) URL이어야 합니다")
        license_ = sr.str_("license", max_len=100)
        if title and url and license_:
            sources.append(SourceSpec(title=title, url=url, license=license_))
    return sources


def _parse_misconceptions(
    r: _Reader,
    validator: Validator | None,
    config: dict[str, Any] | None,
    base_errors: frozenset[tuple[tuple[Any, ...], str]],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, item in enumerate(r.list_("misconceptions") or []):
        prefix = f"misconceptions[{i}]"
        if not isinstance(item, dict):
            r.err(prefix, "매핑이어야 합니다")
            continue
        mr = _Reader(r.issues, r.path, prefix, item)
        mr.check_keys(("id", "text", "config"))
        mid = mr.str_("id", max_len=100, pattern=_KEY_RE, hint="소문자·숫자·-·_")
        if mid is not None:
            if mid in seen:
                mr.err("id", "오개념 id가 중복되었습니다")
            seen.add(mid)
        text = mr.str_("text", max_len=1000)
        override = mr.dict_("config")
        merged = _merged_check(
            validator, config, override, f"{prefix}.config", r.path, r.issues, base_errors
        )
        result.append({"id": mid, "text": text, "config": merged})
    return result


def _parse_verify(
    qr: _Reader,
    verify: dict[str, Any],
    choices: list[str] | None,
    validator: Validator | None,
    config: dict[str, Any] | None,
    base_errors: frozenset[tuple[tuple[Any, ...], str]],
) -> None:
    prefix = qr.field("verify")
    vr = _Reader(qr.issues, qr.path, prefix, verify)
    vr.check_keys(("metric", "pick", "variants"), ("tie",))
    vr.str_("metric", max_len=64)
    vr.enum_("pick", ("min", "max"))
    variants = vr.dict_("variants")
    if variants is not None:
        if not variants:
            vr.err("variants", "비어 있습니다")
        for name, override in variants.items():
            field_ = f"variants.{name}"
            if choices is not None and name not in choices:
                vr.err(field_, "choices에 없는 선택지입니다")
            if not isinstance(override, dict):
                vr.err(field_, "매핑이어야 합니다")
                continue
            _merged_check(
                validator,
                config,
                override,
                vr.field(field_),
                qr.path,
                qr.issues,
                base_errors,
            )
    tie = vr.str_("tie")
    if tie is not None and choices is not None and tie not in choices:
        vr.err("tie", "choices에 없는 선택지입니다")


def _parse_quizzes(
    r: _Reader,
    *,
    is_flagship: bool,
    experiment_concepts: list[str] | None,
    misconception_ids: set[str],
    validator: Validator | None,
    config: dict[str, Any] | None,
    base_errors: frozenset[tuple[tuple[Any, ...], str]],
) -> tuple[list[QuizSpec], int]:
    """Return (valid quizzes, number of quiz entries)."""
    quizzes: list[QuizSpec] = []
    raw = r.list_("quizzes") or []
    seen: set[str] = set()
    for i, item in enumerate(raw):
        prefix = f"quizzes[{i}]"
        if not isinstance(item, dict):
            r.err(prefix, "매핑이어야 합니다")
            continue
        before = len(r.issues.errors)
        qr = _Reader(r.issues, r.path, prefix, item)
        qr.check_keys(_QUIZ_REQUIRED, _QUIZ_OPTIONAL)
        key = qr.str_("id", max_len=64, pattern=_KEY_RE, hint="소문자·숫자·-·_ (예: q1)")
        if key is not None:
            if key.startswith(AI_QUESTION_KEY_PREFIX):
                qr.err("id", f"'{AI_QUESTION_KEY_PREFIX}'로 시작하는 id는 AI 생성 문제용입니다")
            if key in seen:
                qr.err("id", "실험 안에서 퀴즈 id가 중복되었습니다")
            seen.add(key)
        kind = qr.enum_("kind", QUIZ_KINDS)
        body = qr.str_("body", max_len=2000)
        explanation = qr.str_("explanation", max_len=5000)
        hints = qr.str_list("hints", unique=False)
        if hints is not None and len(hints) != 3:
            qr.err("hints", "힌트는 정확히 3단계여야 합니다 (되묻기 → 개념 힌트 → 정답 설명)")

        choices: list[str] | None = None
        if kind in ("predict", "choice"):
            if "choices" not in item:
                qr.err("choices", "predict·choice 퀴즈는 choices가 필요합니다")
            else:
                choices = qr.str_list("choices")
                if choices is not None and len(choices) < 2:
                    qr.err("choices", "선택지는 2개 이상이어야 합니다")
        elif kind == "ox" and item.get("choices") is not None:
            qr.err("choices", "ox 퀴즈는 choices를 쓰지 않습니다 (answer: true/false)")

        answer = item.get("answer")
        if "answer" in item:
            if kind == "ox" and not isinstance(answer, bool):
                qr.err("answer", "ox 퀴즈의 answer는 true/false여야 합니다")
            elif kind in ("predict", "choice"):
                if not isinstance(answer, str):
                    qr.err("answer", "선택지 문자열이어야 합니다")
                elif choices is not None and answer not in choices:
                    qr.err("answer", "answer가 choices에 없습니다")

        misconception = qr.str_("misconception", nullable=True, max_len=100)
        if misconception is not None and misconception not in misconception_ids:
            qr.err("misconception", "misconceptions[].id에 없는 값입니다")

        golden_bell_ok = qr.bool_("golden_bell_ok")

        quiz_concepts: list[str] | None = experiment_concepts
        if "concepts" in item:
            quiz_concepts = qr.str_list("concepts")
            if quiz_concepts is not None and experiment_concepts is not None:
                for j, slug in enumerate(quiz_concepts):
                    if slug not in experiment_concepts:
                        qr.err(f"concepts[{j}]", "실험 concepts에 없는 개념입니다")

        verify = qr.dict_("verify")
        if verify is not None:
            if kind != "predict":
                qr.err("verify", "verify는 predict 퀴즈에만 씁니다")
            else:
                _parse_verify(qr, verify, choices, validator, config, base_errors)
        elif is_flagship and kind == "predict" and "verify" not in item:
            qr.warn("verify", "대표 시뮬레이터의 predict 퀴즈에 verify 블록이 없습니다")

        # quiz_concepts is None without an error of this quiz when it inherits the
        # experiment's invalid `concepts` (already reported): skip the quiz, don't crash.
        if len(r.issues.errors) == before and quiz_concepts is not None:
            assert key and kind and body and explanation and hints is not None
            quizzes.append(
                QuizSpec(
                    key=key,
                    kind=kind,
                    body=body,
                    choices=choices,
                    answer=answer,
                    hints=hints,
                    explanation=explanation,
                    misconception=misconception,
                    golden_bell_ok=bool(golden_bell_ok),
                    concepts=tuple(quiz_concepts),
                )
            )
    return quizzes, len(raw)


def parse_experiment(
    root: Path,
    building: str,
    path: Path,
    bundle: ContentBundle,
    validators: dict[str, Validator],
    declared_concepts: dict[str, str],
    issues: Issues,
) -> ExperimentSpec | None:
    disp = paths.display_path(root, path)
    try:
        raw = paths.read_bytes_under(root, path)
        front, body = split_front_matter(paths.decode_utf8(raw))
        data = load_yaml(front)
    except (paths.UnsafeFileError, ContentYAMLError) as exc:
        issues.error(disp, "", str(exc))
        return None
    if not isinstance(data, dict):
        issues.error(disp, "", "머리말은 매핑이어야 합니다")
        return None
    bad = json_incompatible_path(data)
    if bad is not None:
        issues.error(
            disp,
            bad,
            "JSON으로 저장할 수 없는 값입니다 (날짜·NaN·숫자 키 등은 따옴표로 감싸세요)",
        )
        return None

    before = len(issues.errors)
    r = _Reader(issues, disp, "", data)
    r.check_keys(_EXPERIMENT_REQUIRED, _EXPERIMENT_OPTIONAL)
    slug = r.str_("slug", max_len=100, pattern=_SLUG_RE, hint="소문자·숫자·- (kebab-case)")
    if slug is not None and slug != path.stem:
        r.err("slug", f"파일 이름과 같아야 합니다 ({path.stem})")
    building_field = r.str_("building")
    if building_field is not None and building_field != building:
        r.err("building", f"폴더 이름과 같아야 합니다 ({building})")
    title = r.str_("title", max_len=200)
    type_key = r.str_("type", max_len=64)
    if type_key is not None and type_key not in bundle.types:
        known = ", ".join(sorted(bundle.types))
        r.err("type", f"모르는 실험 타입입니다 (가능: {known})")
    is_flagship = r.bool_("flagship")
    difficulty = r.int_("difficulty", min_=1, max_=3)
    status = r.enum_("status", EXPERIMENT_STATUSES)
    sort_order = r.int_("sort_order", min_=0, max_=MAX_SORT_ORDER)

    bspec = bundle.buildings.get(building)
    is_lab = bspec is not None and bspec.kind == "lab"
    if bspec is not None and bspec.status != "open":
        r.warn("building", f"운영 중이 아닌 건물(status={bspec.status})의 실험입니다")

    concepts = r.str_list("concepts")
    if concepts is not None:
        for j, concept in enumerate(concepts):
            if concept not in declared_concepts:
                r.err(f"concepts[{j}]", f"없는 개념입니다: {concept}")
        if not concepts and is_lab:
            r.err("concepts", "연구동 실험은 개념이 1개 이상 필요합니다")

    config = r.dict_("config")
    validator = validators.get(type_key) if type_key else None
    base_errors: frozenset[tuple[tuple[Any, ...], str]] = frozenset()
    if config is not None and validator is not None:
        base_errors = _schema_errors(validator, config, "config", disp, issues)

    sources = _parse_sources(r)
    misconceptions = _parse_misconceptions(r, validator, config, base_errors)
    misconception_ids = {m["id"] for m in misconceptions if m["id"] is not None}
    quizzes, quiz_count = _parse_quizzes(
        r,
        is_flagship=bool(is_flagship),
        experiment_concepts=concepts,
        misconception_ids=misconception_ids,
        validator=validator,
        config=config,
        base_errors=base_errors,
    )
    if is_lab:
        if quiz_count == 0:
            r.err("quizzes", "연구동 실험은 퀴즈가 1개 이상 필요합니다")
        elif not 2 <= quiz_count <= 3:
            r.warn("quizzes", f"퀴즈는 2~3개를 권장합니다 (현재 {quiz_count}개)")
    if not _H2_RE.search(body):
        issues.warn(disp, "", "본문에 `##` 소제목이 없습니다 (조교 RAG 청크 단위)")

    if len(issues.errors) != before:
        return None
    assert slug and title and type_key and status and difficulty is not None
    assert is_flagship is not None and concepts is not None and config is not None
    return ExperimentSpec(
        slug=slug,
        building=building,
        title=title,
        type_key=type_key,
        is_flagship=is_flagship,
        difficulty=difficulty,
        concepts=tuple(concepts),
        status=status,
        config=config,
        misconceptions=misconceptions,
        sort_order=(
            sort_order
            if sort_order is not None
            else (FLAGSHIP_SORT_ORDER if is_flagship else DEFAULT_SORT_ORDER)
        ),
        quizzes=tuple(quizzes),
        sources=tuple(sources),
        body=body,
        content_path=disp,
        content_hash=hashlib.sha256(raw).hexdigest(),
    )


# ---------------------------------------------------------------------------
# whole tree


def _is_skipped(name: str) -> bool:
    return name.startswith((".", "_")) or name in paths.IGNORED_NAMES


def load_content(
    root: Path, schema_dir: Path, *, only: str | None = None
) -> tuple[ContentBundle, Issues]:
    """Parse and validate everything under `root`.

    With `only`, experiment files of other buildings are not parsed (their slugs are still
    collected); buildings, types and every `_concepts.yaml` are always loaded because
    concepts are referenced across buildings.
    """
    issues = Issues()
    bundle = ContentBundle(root=root, only=only)
    validators = load_types(root, schema_dir, bundle, issues)
    known_buildings = load_buildings(root, bundle, issues)

    experiment_files: list[tuple[str, Path]] = []
    concept_files: list[tuple[str, Path]] = []
    slug_owner: dict[str, str] = {}
    for entry in paths.list_dir(root):
        if entry.name == paths.BUILDINGS_FILE or _is_skipped(entry.name):
            continue
        disp = paths.display_path(root, entry.path)
        if entry.is_symlink:
            issues.error(disp, "", "심볼릭 링크는 허용하지 않습니다")
            continue
        if not entry.is_dir:
            issues.warn(disp, "", "건물 폴더 밖의 파일은 무시합니다")
            continue
        if entry.name not in known_buildings:
            issues.error(disp, "", f"{paths.BUILDINGS_FILE}에 없는 건물 폴더입니다")
            continue
        for child in paths.list_dir(entry.path):
            child_disp = paths.display_path(root, child.path)
            if child.name == paths.CONCEPTS_FILE:
                concept_files.append((entry.name, child.path))
                continue
            if _is_skipped(child.name):
                continue
            if child.is_symlink:
                issues.error(child_disp, "", "심볼릭 링크는 허용하지 않습니다")
            elif child.is_dir:
                issues.warn(child_disp, "", "건물 폴더 안의 하위 폴더는 무시합니다")
            elif not child.name.endswith(".md"):
                issues.warn(child_disp, "", "실험 파일(.md)이 아니라서 무시합니다")
            else:
                stem = child.name.removesuffix(".md")
                bundle.all_experiment_slugs.add(stem)
                if stem in slug_owner:
                    issues.error(
                        child_disp,
                        "slug",
                        f"실험 slug가 다른 건물과 겹칩니다 (이미 {slug_owner[stem]})",
                    )
                    continue
                slug_owner[stem] = child_disp
                if only is None or entry.name == only:
                    experiment_files.append((entry.name, child.path))

    declared_concepts: dict[str, str] = {}
    for building, path in concept_files:
        load_concepts(root, building, path, bundle, declared_concepts, issues)
    check_concept_graph(bundle, declared_concepts, issues)

    flagship_owner: dict[str, str] = {}
    for building, path in experiment_files:
        spec = parse_experiment(root, building, path, bundle, validators, declared_concepts, issues)
        if spec is None:
            continue
        if spec.is_flagship:
            if building in flagship_owner:
                issues.error(
                    spec.content_path,
                    "flagship",
                    f"건물마다 대표 실험은 1개입니다 (이미 {flagship_owner[building]})",
                )
                continue
            flagship_owner[building] = spec.content_path
        bundle.experiments[spec.slug] = spec
    return bundle, issues

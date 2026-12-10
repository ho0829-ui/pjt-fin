"""Parsing and validation rules (no DB)."""

import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from tests.conftest import REPO_ROOT, SCHEMA_DIR
from tests.content_helpers import edit_front_matter, edit_yaml, has_issue

from app.content.loader import ContentYAMLError, load_yaml, split_front_matter
from app.content.paths import MAX_FILE_BYTES, find_content_root
from app.content.spec import ContentBundle, Issues
from app.content.validate import _find_cycles, load_content

CPU = "content/os/cpu-scheduling.md"
TCP = "content/network/tcp-handshake.md"
OS_CONCEPTS = "content/os/_concepts.yaml"
NET_CONCEPTS = "content/network/_concepts.yaml"
BUILDINGS = "content/_buildings.yaml"


def _load(root: Path, **kwargs: Any) -> tuple[ContentBundle, Issues]:
    return load_content(root, SCHEMA_DIR, **kwargs)


def test_fixture_content_is_valid(content_root: Path) -> None:
    bundle, issues = _load(content_root)
    assert issues.errors == []
    assert issues.warnings == []
    assert sorted(bundle.experiments) == ["cache-toggle", "cpu-scheduling", "tcp-handshake"]
    assert len(bundle.types) == 6
    assert len(bundle.concepts) == 7
    cpu = bundle.experiments["cpu-scheduling"]
    assert cpu.content_path == CPU
    assert cpu.sort_order == 1  # flagship default
    assert bundle.experiments["cache-toggle"].sort_order == 100
    assert bundle.experiments["tcp-handshake"].sort_order == 2  # explicit
    assert cpu.body.startswith("\n## 개념 소개\n")  # stored exactly as written
    # Q6: misconception config stored merged with the base config
    rr = cpu.misconceptions[1]
    assert rr["id"] == "rr-always-fast"
    assert rr["config"]["algorithm"] == "RR"
    assert rr["config"]["context_switch"] == 0
    assert len(rr["config"]["processes"]) == 2  # arrays replaced, not merged
    # Q7: quiz concepts default to the experiment's concepts
    assert cpu.quizzes[0].concepts == cpu.concepts
    assert cpu.quizzes[1].concepts == ("round-robin",)


def test_repo_content_and_template_are_valid(tmp_path: Path) -> None:
    repo_content = REPO_ROOT / "content"
    _, issues = load_content(repo_content, SCHEMA_DIR)
    assert issues.errors == [], [str(i) for i in issues.errors]

    # _template.md (with its new optional fields) must stay a valid experiment
    root = tmp_path / "content"
    (root / "os").mkdir(parents=True)
    shutil.copy(repo_content / "_buildings.yaml", root / "_buildings.yaml")
    shutil.copy(repo_content / "os" / "_concepts.yaml", root / "os" / "_concepts.yaml")
    shutil.copy(repo_content / "_template.md", root / "os" / "cpu-scheduling.md")
    bundle, issues = load_content(root, SCHEMA_DIR)
    assert issues.errors == [], [str(i) for i in issues.errors]
    assert "cpu-scheduling" in bundle.experiments


def test_find_content_root_from_nested_dir() -> None:
    assert find_content_root((REPO_ROOT / "services" / "worker",)) == REPO_ROOT / "content"


Mutation = Callable[[dict[str, Any]], None]


def _set(path: str, value: Any) -> Mutation:
    def mutate(data: dict[str, Any]) -> None:
        target: Any = data
        parts = path.split(".")
        for part in parts[:-1]:
            target = target[int(part)] if part.isdigit() else target[part]
        last = parts[-1]
        if last.isdigit():
            target[int(last)] = value
        else:
            target[last] = value

    return mutate


def _delete(path: str) -> Mutation:
    def mutate(data: dict[str, Any]) -> None:
        target: Any = data
        parts = path.split(".")
        for part in parts[:-1]:
            target = target[int(part)] if part.isdigit() else target[part]
        last = parts[-1]
        del target[int(last) if last.isdigit() else last]

    return mutate


EXPERIMENT_CASES: list[tuple[str, str, Mutation, str, str]] = [
    ("os/cpu-scheduling.md", "config-range", _set("config.quantum", 99), "config.quantum", ""),
    (
        "os/cpu-scheduling.md",
        "config-extra",
        _set("config.speed", 3),
        "config",
        "Additional properties",
    ),
    (
        "os/cpu-scheduling.md",
        "misconception-merged",
        _set("misconceptions.1.config.quantum", 0),
        "misconceptions[1].config.quantum",
        "병합 결과",
    ),
    (
        "os/cpu-scheduling.md",
        "verify-variant-merged",
        _set("quizzes.0.verify.variants.RR.algorithm", "LIFO"),
        "quizzes[0].verify.variants.RR.algorithm",
        "병합 결과",
    ),
    (
        "os/cpu-scheduling.md",
        "verify-variant-not-choice",
        _set("quizzes.0.verify.variants.FCFS", {"algorithm": "FCFS"}),
        "quizzes[0].verify.variants.FCFS",
        "choices",
    ),
    (
        "os/cpu-scheduling.md",
        "unknown-concept",
        _set("concepts", ["process", "nope"]),
        "concepts[1]",
        "없는 개념",
    ),
    (
        "os/cpu-scheduling.md",
        "quiz-concept-not-subset",
        _set("quizzes.1.concepts", ["tcp"]),
        "quizzes[1].concepts[0]",
        "실험 concepts",
    ),
    ("os/cpu-scheduling.md", "missing-title", _delete("title"), "title", "필수"),
    (
        "os/cpu-scheduling.md",
        "unknown-field",
        _set("golden_bel_ok", True),
        "golden_bel_ok",
        "모르는",
    ),
    ("os/cpu-scheduling.md", "slug-mismatch", _set("slug", "cpu"), "slug", "파일 이름"),
    ("os/cpu-scheduling.md", "building-mismatch", _set("building", "network"), "building", "폴더"),
    (
        "os/cpu-scheduling.md",
        "unknown-type",
        _set("type", "quantum_sim"),
        "type",
        "모르는 실험 타입",
    ),
    ("os/cpu-scheduling.md", "difficulty", _set("difficulty", 5), "difficulty", "범위"),
    ("os/cpu-scheduling.md", "flagship-type", _set("flagship", "yes"), "flagship", "true/false"),
    ("os/cpu-scheduling.md", "status", _set("status", "review"), "status", "draft | published"),
    (
        "os/cpu-scheduling.md",
        "misconception-ref",
        _set("quizzes.0.misconception", "nope"),
        "quizzes[0].misconception",
        "misconceptions",
    ),
    (
        "os/cpu-scheduling.md",
        "hints-2",
        _set("quizzes.0.hints", ["a", "b"]),
        "quizzes[0].hints",
        "3단계",
    ),
    (
        "os/cpu-scheduling.md",
        "duplicate-misconception",
        _set("misconceptions.1.id", "sjf-always-optimal"),
        "misconceptions[1].id",
        "중복",
    ),
    (
        "network/tcp-handshake.md",
        "duplicate-quiz-id",
        _set("quizzes.1.id", "q1"),
        "quizzes[1].id",
        "중복",
    ),
    ("network/tcp-handshake.md", "ai-key", _set("quizzes.0.id", "ai-123"), "quizzes[0].id", "AI"),
    (
        "network/tcp-handshake.md",
        "answer-not-in-choices",
        _set("quizzes.0.answer", "5"),
        "quizzes[0].answer",
        "choices에 없습니다",
    ),
    (
        "network/tcp-handshake.md",
        "choice-without-choices",
        _delete("quizzes.0.choices"),
        "quizzes[0].choices",
        "필요",
    ),
    (
        "network/tcp-handshake.md",
        "ox-answer",
        _set("quizzes.1.answer", "O"),
        "quizzes[1].answer",
        "true/false",
    ),
    (
        "network/tcp-handshake.md",
        "ox-choices",
        _set("quizzes.1.choices", ["O", "X"]),
        "quizzes[1].choices",
        "ox",
    ),
    (
        "network/tcp-handshake.md",
        "verify-non-predict",
        _set("quizzes.0.verify", {"metric": "x", "pick": "min", "variants": {"3": {}}}),
        "quizzes[0].verify",
        "predict",
    ),
    ("network/tcp-handshake.md", "lab-no-quizzes", _set("quizzes", []), "quizzes", "1개 이상"),
    ("network/tcp-handshake.md", "lab-no-concepts", _set("concepts", []), "concepts", "1개 이상"),
    (
        "network/tcp-handshake.md",
        "panel-schema",
        _set("config.steps", []),
        "config.steps",
        "",
    ),
    (
        "network/tcp-handshake.md",
        "source-url",
        _set("sources.0.url", "ftp://x"),
        "sources[0].url",
        "URL",
    ),
    ("network/tcp-handshake.md", "nan", _set("difficulty", float("nan")), "difficulty", "JSON"),
]


@pytest.mark.parametrize(
    ("rel", "case", "mutate", "field", "needle"),
    EXPERIMENT_CASES,
    ids=[c[1] for c in EXPERIMENT_CASES],
)
def test_experiment_rule(
    content_root: Path, rel: str, case: str, mutate: Mutation, field: str, needle: str
) -> None:
    edit_front_matter(content_root / rel, mutate)
    bundle, issues = _load(content_root)
    assert has_issue(issues.errors, f"content/{rel}", field, needle), [
        str(i) for i in issues.errors
    ]
    assert rel.split("/")[1].removesuffix(".md") not in bundle.experiments


def test_all_errors_are_collected_in_one_pass(content_root: Path) -> None:
    edit_front_matter(content_root / "os/cpu-scheduling.md", _set("config.quantum", 99))
    edit_front_matter(content_root / "os/cpu-scheduling.md", _set("concepts.0", "nope"))
    edit_front_matter(content_root / "network/tcp-handshake.md", _set("quizzes.2.id", "q1"))
    edit_yaml(content_root / "os/_concepts.yaml", _set("0.prerequisites", ["context-switch"]))
    _, issues = _load(content_root)
    assert has_issue(issues.errors, CPU, "config.quantum")
    assert has_issue(issues.errors, CPU, "concepts[0]", "없는 개념입니다: nope")
    assert has_issue(issues.errors, TCP, "quizzes[2].id", "중복")
    assert has_issue(
        issues.errors,
        OS_CONCEPTS,
        "[1].prerequisites",
        "선행 개념이 순환합니다: context-switch → process → context-switch",
    )
    assert len(issues.errors) == 4, [str(i) for i in issues.errors]


def test_concept_rules(content_root: Path) -> None:
    edit_yaml(content_root / "network/_concepts.yaml", _set("1.prerequisites", ["nope"]))
    edit_yaml(
        content_root / "network/_concepts.yaml",
        lambda data: data.append({"slug": "process", "name": "중복"}),
    )
    _, issues = _load(content_root)
    assert has_issue(issues.errors, NET_CONCEPTS, "[1].prerequisites[0]", "없는 개념입니다: nope")
    # files are read in sorted order (network before os), so os/ holds the duplicate
    assert has_issue(issues.errors, OS_CONCEPTS, "[0].slug", NET_CONCEPTS)


def test_self_prerequisite_is_a_cycle(content_root: Path) -> None:
    edit_yaml(content_root / "network/_concepts.yaml", _set("1.prerequisites", ["dns"]))
    _, issues = _load(content_root)
    assert has_issue(issues.errors, NET_CONCEPTS, "[1].prerequisites", "dns → dns")


def test_find_cycles_reports_each_cycle_once() -> None:
    graph = {"a": ("b",), "b": ("c",), "c": ("a",), "d": ("a", "d"), "e": ()}
    assert _find_cycles(graph) == [["a", "b", "c", "a"], ["d", "d"]]


def test_building_rules(content_root: Path) -> None:
    def mutate(data: dict[str, Any]) -> None:
        data["buildings"][0]["module_key"] = "os"  # lab with module_key
        data["buildings"][1]["color"] = "blue"
        data["buildings"][2].pop("module_key")  # facility without module_key
        data["buildings"].append(
            {
                "slug": "lounge",
                "kind": "facility",
                "name": "라운지",
                "status": "open",
                "map_slot": "lab-1",  # duplicate
                "module_key": "lounge",
                "color": "#F07167",
                "sort_order": 10,
                "theme": "cafe",  # facility with theme
            }
        )

    edit_yaml(content_root / "_buildings.yaml", mutate)
    _, issues = _load(content_root)
    assert has_issue(issues.errors, BUILDINGS, "buildings[0].module_key", "lab")
    assert has_issue(issues.errors, BUILDINGS, "buildings[1].color", "#RRGGBB")
    assert has_issue(issues.errors, BUILDINGS, "buildings[2].module_key", "필요")
    assert has_issue(issues.errors, BUILDINGS, "buildings[3].map_slot", "buildings[0]")
    assert has_issue(issues.errors, BUILDINGS, "buildings[3].theme", "facility")


def test_unknown_building_folder_and_duplicate_slug(content_root: Path) -> None:
    (content_root / "misc").mkdir()
    shutil.copy(content_root / "os/cpu-scheduling.md", content_root / "network/cpu-scheduling.md")
    _, issues = _load(content_root)
    assert has_issue(issues.errors, "content/misc", "", "건물 폴더")
    assert has_issue(issues.errors, CPU, "slug", "content/network/cpu-scheduling.md")


def test_one_flagship_per_building(content_root: Path) -> None:
    second = content_root / "os/cpu-scheduling-2.md"
    shutil.copy(content_root / "os/cpu-scheduling.md", second)
    edit_front_matter(second, _set("slug", "cpu-scheduling-2"))
    _, issues = _load(content_root)
    # cpu-scheduling-2.md sorts first, so the original file is the second flagship
    assert has_issue(issues.errors, CPU, "flagship", "content/os/cpu-scheduling-2.md")


def test_warnings_do_not_fail(content_root: Path) -> None:
    edit_front_matter(content_root / "os/cpu-scheduling.md", _delete("quizzes.0.verify"))
    edit_front_matter(content_root / "network/tcp-handshake.md", _delete("quizzes.2"))
    edit_front_matter(content_root / "network/tcp-handshake.md", _delete("quizzes.1"))
    path = content_root / "control-room/cache-toggle.md"
    path.write_text(path.read_text(encoding="utf-8").replace("## ", "### "), encoding="utf-8")
    bundle, issues = _load(content_root)
    assert issues.errors == []
    assert has_issue(issues.warnings, CPU, "quizzes[0].verify", "verify")
    assert has_issue(issues.warnings, TCP, "quizzes", "2~3개")
    assert has_issue(issues.warnings, "content/control-room/cache-toggle.md", "", "소제목")
    assert len(bundle.experiments) == 3


def test_only_parses_one_building_but_all_concepts(content_root: Path) -> None:
    edit_front_matter(content_root / "os/cpu-scheduling.md", _set("config.quantum", 99))
    bundle, issues = _load(content_root, only="network")
    assert issues.errors == []
    assert sorted(bundle.experiments) == ["tcp-handshake"]
    assert len(bundle.concepts) == 7
    assert bundle.all_experiment_slugs == {"cache-toggle", "cpu-scheduling", "tcp-handshake"}

    edit_yaml(content_root / "os/_concepts.yaml", _set("0.name", ""))
    _, issues = _load(content_root, only="network")
    assert has_issue(issues.errors, OS_CONCEPTS, "[0].name")


# -- untrusted input ---------------------------------------------------------


def test_yaml_rejects_aliases_anchors_and_duplicate_keys() -> None:
    with pytest.raises(ContentYAMLError, match="앵커"):
        load_yaml("a: &x [1, 2]\nb: 1\n")
    with pytest.raises(ContentYAMLError, match="별칭"):
        load_yaml("a: *x\n")
    bomb = "a: &a [x, x]\nb: &b [*a, *a]\nc: &c [*b, *b]\n"
    with pytest.raises(ContentYAMLError):
        load_yaml(bomb)
    with pytest.raises(ContentYAMLError, match="중복"):
        load_yaml("a: 1\na: 2\n")
    with pytest.raises(ContentYAMLError, match=r"줄 \d+, 열 \d+"):
        load_yaml("a: [1, 2\n")
    with pytest.raises(ContentYAMLError):
        load_yaml("!!python/object/apply:os.system ['true']\n")


def test_yaml_keeps_dates_as_strings() -> None:
    assert load_yaml("d: 2026-12-10\n") == {"d": "2026-12-10"}


def test_front_matter_split() -> None:
    assert split_front_matter("---\na: 1\n---\n\n## h\nbody") == ("a: 1\n", "\n## h\nbody")
    assert split_front_matter("---\r\na: 1\r\n---\r\nbody\r\n") == ("a: 1\r\n", "body\r\n")
    assert split_front_matter("---\n---\n") == ("", "")
    with pytest.raises(ContentYAMLError, match="시작"):
        split_front_matter("a: 1\n---\n")
    with pytest.raises(ContentYAMLError, match="닫는"):
        split_front_matter("---\na: 1\n")


def test_alias_in_experiment_is_reported(content_root: Path) -> None:
    path = content_root / "network/tcp-handshake.md"
    text = path.read_text(encoding="utf-8").replace("difficulty: 1", "difficulty: &d 1")
    path.write_text(text, encoding="utf-8")
    _, issues = _load(content_root)
    assert has_issue(issues.errors, TCP, "", "앵커")


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="symlinks unsupported")
def test_symlinks_are_rejected(content_root: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    shutil.copy(content_root / "network/tcp-handshake.md", outside)
    (content_root / "network/tcp-handshake.md").unlink()
    (content_root / "network/tcp-handshake.md").symlink_to(outside)
    (content_root / "ds").symlink_to(tmp_path, target_is_directory=True)
    (content_root / "os/_concepts.yaml").rename(tmp_path / "concepts.yaml")
    (content_root / "os/_concepts.yaml").symlink_to(tmp_path / "concepts.yaml")
    _, issues = _load(content_root)
    assert has_issue(issues.errors, TCP, "", "심볼릭 링크")
    assert has_issue(issues.errors, "content/ds", "", "심볼릭 링크")
    assert has_issue(issues.errors, OS_CONCEPTS, "", "심볼릭 링크")


def test_oversized_and_non_utf8_files_are_rejected(content_root: Path) -> None:
    big = content_root / "network/tcp-handshake.md"
    big.write_text(big.read_text(encoding="utf-8") + "x" * MAX_FILE_BYTES, encoding="utf-8")
    (content_root / "control-room/cache-toggle.md").write_bytes(b"---\ntitle: \xff\n---\n")
    _, issues = _load(content_root)
    assert has_issue(issues.errors, TCP, "", "너무 큽니다")
    assert has_issue(issues.errors, "content/control-room/cache-toggle.md", "", "UTF-8")


# -- review follow-ups (#22) ---------------------------------------------------


@pytest.mark.parametrize(
    "mutate",
    [_set("concepts", "not-a-list"), _delete("concepts"), _set("concepts", None)],
    ids=["not-a-list", "missing", "null"],
)
def test_bad_experiment_concepts_with_inheriting_quiz_is_reported(
    content_root: Path, mutate: Mutation
) -> None:
    # quizzes[0] has no `concepts` of its own, so it inherits the (invalid) experiment
    # concepts: this used to crash on `assert quiz_concepts is not None`.
    path = content_root / "os/cpu-scheduling.md"
    edit_front_matter(path, mutate)
    edit_front_matter(path, _delete("quizzes.1.concepts"))
    bundle, issues = _load(content_root)
    assert has_issue(issues.errors, CPU, "concepts"), [str(i) for i in issues.errors]
    assert "cpu-scheduling" not in bundle.experiments
    assert all(i.path == CPU and i.field == "concepts" for i in issues.errors), [
        str(i) for i in issues.errors
    ]


def test_building_sort_order_has_an_upper_bound(content_root: Path) -> None:
    edit_yaml(content_root / "_buildings.yaml", _set("buildings.0.sort_order", 3_000_000_000))
    _, issues = _load(content_root)
    assert has_issue(issues.errors, BUILDINGS, "buildings[0].sort_order", "범위(0~100000)")


def test_nul_characters_are_validation_errors(content_root: Path) -> None:
    # Postgres TEXT/JSONB cannot store U+0000: report it (exit 1) instead of a DB error (exit 2)
    tcp = content_root / "network/tcp-handshake.md"
    tcp.write_text(tcp.read_text(encoding="utf-8") + "\nnul\x00here\n", encoding="utf-8")
    edit_front_matter(content_root / "os/cpu-scheduling.md", _set("title", "CPU\x00"))
    edit_yaml(content_root / "network/_concepts.yaml", _set("0.name", "\x00"))
    bundle, issues = _load(content_root)
    assert has_issue(issues.errors, TCP, "", "NUL 문자(\\x00)가 들어 있습니다"), [
        str(i) for i in issues.errors
    ]
    assert has_issue(issues.errors, CPU, "", "NUL 문자(\\0)는 쓸 수 없습니다 (title)")
    assert has_issue(issues.errors, NET_CONCEPTS, "", "([0].name)")
    assert sorted(bundle.experiments) == ["cache-toggle"]


def test_nul_in_buildings_file_is_a_validation_error(content_root: Path) -> None:
    edit_yaml(content_root / "_buildings.yaml", _set("buildings.2.name", "관제\x00실"))
    _, issues = _load(content_root)
    # like a YAML syntax error, the whole file is rejected (folders then report unknown)
    needle = "NUL 문자(\\0)는 쓸 수 없습니다 (buildings[2].name)"
    assert has_issue(issues.errors, BUILDINGS, "", needle)


def test_yaml_nul_escapes_are_rejected() -> None:
    for text in ('a: "x\\0"\n', 'a: ["\\x00"]\n', '"k\\u0000": 1\n', '"\\0"\n'):
        with pytest.raises(ContentYAMLError, match="NUL"):
            load_yaml(text)

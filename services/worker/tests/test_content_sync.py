"""Content sync against a real temporary DB (campus_test_*)."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from tests.conftest import SCHEMA_DIR
from tests.content_helpers import (
    edit_front_matter,
    edit_yaml,
    execute,
    fetch,
    has_issue,
    snapshot,
    sync,
    table_counts,
)

from app.content.sync import STATUS_CONFLICT, STATUS_INVALID, SyncUsageError
from campus_common.db import get_session_factory

pytestmark = pytest.mark.usefixtures("db_url")

FIXTURE_ROWS = {
    "experiment_types": 6,
    "buildings": 3,
    "concepts": 7,
    "concept_prerequisites": 7,
    "experiments": 3,
    "experiment_concepts": 6,
    "questions": 5,
    "question_concepts": 10,  # cpu q1 4 + q2 1, tcp q1 2 + q2 2 (default) + q3 1
}
TCP = "content/network/tcp-handshake.md"
CPU = "content/os/cpu-scheduling.md"


async def _ids() -> dict[str, Any]:
    return {
        "buildings": dict(await fetch("SELECT slug, id FROM buildings")),
        "concepts": dict(await fetch("SELECT slug, id FROM concepts")),
        "experiments": dict(await fetch("SELECT slug, id FROM experiments")),
        "questions": {
            (slug, key): qid
            for slug, key, qid in await fetch(
                "SELECT e.slug, q.key, q.id FROM questions q "
                "JOIN experiments e ON e.id = q.experiment_id"
            )
        },
    }


async def _insert_user() -> int:
    async with get_session_factory()() as session:
        user_id = (
            await session.execute(
                text(
                    "INSERT INTO users (email, nickname, role) "
                    "VALUES ('t@example.com', 'tester', 'researcher') RETURNING id"
                )
            )
        ).scalar_one()
        await session.commit()
    return int(user_id)


async def test_sync_creates_expected_rows(content_root: Path) -> None:
    report = await sync(content_root)
    assert report.ok and report.committed, [str(e) for e in report.errors]
    assert {t: c.created for t, c in report.counts.items()} == FIXTURE_ROWS
    assert await table_counts() == FIXTURE_ROWS
    assert sorted((c.slug, c.change) for c in report.changed_experiments) == [
        ("cache-toggle", "created"),
        ("cpu-scheduling", "created"),
        ("tcp-handshake", "created"),
    ]

    [cpu] = await fetch(
        "SELECT e.content_path, e.content, e.is_flagship, e.sort_order, e.status, "
        "e.misconceptions, b.slug, e.type_key FROM experiments e "
        "JOIN buildings b ON b.id = e.building_id WHERE e.slug = 'cpu-scheduling'"
    )
    assert cpu.content_path == CPU
    assert cpu.content.startswith("\n## 개념 소개\n")
    assert (cpu.is_flagship, cpu.sort_order, cpu.status) == (True, 1, "published")
    assert cpu.misconceptions[0] == {
        "id": "sjf-always-optimal",
        "text": "SJF는 도착 시간과 상관없이 항상 평균 대기 시간이 가장 짧다",
        "config": {
            "algorithm": "SJF",
            "quantum": 2,
            "context_switch": 0,
            "processes": [
                {"id": "P1", "arrival": 0, "burst": 14},
                {"id": "P2", "arrival": 1, "burst": 3},
                {"id": "P3", "arrival": 2, "burst": 1},
                {"id": "P4", "arrival": 3, "burst": 1},
            ],
        },
    }
    assert (cpu.slug, cpu.type_key) == ("os", "cpu_scheduler")

    questions = await fetch(
        "SELECT q.key, q.kind, q.choices IS NULL AS no_choices, q.answer, q.source, "
        "q.verified, q.golden_bell_ok, q.misconception FROM questions q "
        "JOIN experiments e ON e.id = q.experiment_id WHERE e.slug = 'cpu-scheduling' "
        "ORDER BY q.key"
    )
    assert [tuple(q) for q in questions] == [
        ("q1", "predict", False, "RR", "content", True, False, "sjf-always-optimal"),
        ("q2", "ox", True, False, "content", True, True, "rr-always-fast"),
    ]
    links = await fetch(
        "SELECT c.slug FROM question_concepts qc JOIN concepts c ON c.id = qc.concept_id "
        "JOIN questions q ON q.id = qc.question_id JOIN experiments e ON e.id = q.experiment_id "
        "WHERE e.slug = 'cpu-scheduling' AND q.key = 'q2'"
    )
    assert [r.slug for r in links] == ["round-robin"]

    [ctrl] = await fetch(
        "SELECT kind, module_key, theme, color, map_slot FROM buildings WHERE slug='control-room'"
    )
    assert tuple(ctrl) == ("facility", "control_room", None, "#22C7D6", "facility-1")
    types = dict(await fetch("SELECT key, version FROM experiment_types"))
    assert set(types.values()) == {1}
    [panel] = await fetch("SELECT name, config_schema FROM experiment_types WHERE key='panel'")
    assert panel.name == "일반 실험"
    assert panel.config_schema == json.loads((SCHEMA_DIR / "panel.json").read_text())


async def test_resync_same_content_changes_nothing(content_root: Path) -> None:
    await sync(content_root)
    ids_before = await _ids()
    rows_before = await snapshot()

    report = await sync(content_root)
    assert report.ok and report.total_changes == 0
    assert report.changed_experiments == []
    assert report.counts["experiments"].unchanged == 3
    assert report.counts["buildings"].unchanged == 3
    assert await _ids() == ids_before
    assert await snapshot() == rows_before  # includes updated_at

    forced = await sync(content_root, force=True)
    assert forced.ok and forced.total_changes == 0
    assert forced.counts["questions"].unchanged == 5
    assert await snapshot() == rows_before


async def test_editing_one_file_updates_only_that_experiment(content_root: Path) -> None:
    await sync(content_root)
    ids_before = await _ids()
    hashes_before = dict(await fetch("SELECT slug, content_hash FROM experiments"))

    edit_front_matter(content_root / "network/tcp-handshake.md", lambda d: d.update(title="TCP!"))
    report = await sync(content_root)
    assert report.ok
    assert report.counts["experiments"].updated == 1
    assert report.counts["experiments"].unchanged == 2
    assert report.counts["questions"].unchanged == 3
    assert [(c.slug, c.change) for c in report.changed_experiments] == [
        ("tcp-handshake", "updated")
    ]
    hashes_after = dict(await fetch("SELECT slug, content_hash FROM experiments"))
    assert hashes_after["tcp-handshake"] != hashes_before["tcp-handshake"]
    assert hashes_after["cpu-scheduling"] == hashes_before["cpu-scheduling"]
    assert hashes_after["cache-toggle"] == hashes_before["cache-toggle"]
    assert await _ids() == ids_before
    [title] = await fetch("SELECT title FROM experiments WHERE slug='tcp-handshake'")
    assert title.title == "TCP!"


async def test_quiz_removed_and_added_keeps_other_ids(content_root: Path) -> None:
    await sync(content_root)
    before = (await _ids())["questions"]

    def mutate(data: dict[str, Any]) -> None:
        q4 = dict(data["quizzes"][1], id="q4", body="새 문제")
        del data["quizzes"][1]  # q2
        data["quizzes"].append(q4)

    edit_front_matter(content_root / "network/tcp-handshake.md", mutate)
    report = await sync(content_root)
    assert report.ok, [str(e) for e in report.errors]
    assert report.counts["questions"].created == 1
    assert report.counts["questions"].deleted == 1
    after = (await _ids())["questions"]
    assert after[("tcp-handshake", "q1")] == before[("tcp-handshake", "q1")]
    assert after[("tcp-handshake", "q3")] == before[("tcp-handshake", "q3")]
    assert ("tcp-handshake", "q2") not in after
    assert after[("tcp-handshake", "q4")] not in before.values()
    [orphans] = await fetch(
        "SELECT count(*) AS n FROM question_concepts WHERE question_id = :qid",
        qid=before[("tcp-handshake", "q2")],
    )
    assert orphans.n == 0


@pytest.mark.parametrize("record", ["quiz_attempt", "golden_bell"])
async def test_removing_quiz_with_records_fails_and_rolls_back(
    content_root: Path, record: str
) -> None:
    await sync(content_root)
    q2 = (await _ids())["questions"][("tcp-handshake", "q2")]
    if record == "quiz_attempt":
        user_id = await _insert_user()
        await execute(
            "INSERT INTO quiz_attempts (user_id, question_id, context, answer, is_correct) "
            "VALUES (:u, :q, 'experiment', 'true'::jsonb, true)",
            u=user_id,
            q=q2,
        )
    else:
        await execute(
            "INSERT INTO gb_events (id, title, scheduled_at) OVERRIDING SYSTEM VALUE "
            "VALUES (1, 'gb', now())"
        )
        await execute(
            "INSERT INTO gb_questions (event_id, seq, question_id) VALUES (1, 1, :q)", q=q2
        )
    rows_before = await snapshot()

    def mutate(data: dict[str, Any]) -> None:
        data["title"] = "바뀐 제목"  # would be applied in the same transaction
        del data["quizzes"][1]

    edit_front_matter(content_root / "network/tcp-handshake.md", mutate)
    report = await sync(content_root)
    assert report.status == STATUS_CONFLICT and not report.committed
    expected = "풀이 기록 1건" if record == "quiz_attempt" else "골든벨 출제 1건"
    assert has_issue(report.errors, TCP, "quizzes", expected)
    assert has_issue(report.errors, TCP, "quizzes", "'q2'")
    assert await snapshot() == rows_before


async def test_invalid_content_reports_all_errors_and_writes_nothing(content_root: Path) -> None:
    await sync(content_root)
    rows_before = await snapshot()

    edit_front_matter(
        content_root / "os/cpu-scheduling.md", lambda d: d["config"].update(quantum=99)
    )
    edit_front_matter(
        content_root / "network/tcp-handshake.md",
        lambda d: (d["concepts"].append("nope"), d["quizzes"][1].update(id="q1")),
    )
    edit_yaml(
        content_root / "os/_concepts.yaml",
        lambda data: data[0].update(prerequisites=["context-switch"]),
    )
    report = await sync(content_root)
    assert report.status == STATUS_INVALID and not report.committed
    rendered = sorted(str(e) for e in report.errors)
    assert rendered == [
        "content/network/tcp-handshake.md: concepts[2]: 없는 개념입니다: nope",
        "content/network/tcp-handshake.md: quizzes[1].id: 실험 안에서 퀴즈 id가 중복되었습니다",
        "content/os/_concepts.yaml: [1].prerequisites: 선행 개념이 순환합니다: "
        "context-switch → process → context-switch",
        "content/os/cpu-scheduling.md: config.quantum: 99 is greater than the maximum of 10",
    ]
    assert await snapshot() == rows_before


async def test_dry_run_reports_but_rolls_back(content_root: Path) -> None:
    report = await sync(content_root, dry_run=True)
    assert report.ok and report.dry_run and not report.committed
    assert {t: c.created for t, c in report.counts.items()} == FIXTURE_ROWS
    assert len(report.changed_experiments) == 3
    assert await table_counts() == dict.fromkeys(FIXTURE_ROWS, 0)


async def test_removed_experiment_is_retired_then_restored(content_root: Path) -> None:
    await sync(content_root)
    ids_before = await _ids()
    saved = (content_root / "network/tcp-handshake.md").read_bytes()
    (content_root / "network/tcp-handshake.md").unlink()

    report = await sync(content_root)
    assert report.ok
    assert report.counts["experiments"].retired == 1
    assert [(c.slug, c.change) for c in report.changed_experiments] == [
        ("tcp-handshake", "retired")
    ]
    assert has_issue(report.warnings, TCP, "", "draft")
    [row] = await fetch("SELECT status FROM experiments WHERE slug='tcp-handshake'")
    assert row.status == "draft"
    verified = await fetch(
        "SELECT DISTINCT q.verified FROM questions q JOIN experiments e "
        "ON e.id = q.experiment_id WHERE e.slug='tcp-handshake'"
    )
    assert [v.verified for v in verified] == [False]
    assert await _ids() == ids_before

    again = await sync(content_root)
    assert again.ok and again.total_changes == 0  # already draft

    (content_root / "network/tcp-handshake.md").write_bytes(saved)
    restored = await sync(content_root)
    assert [(c.slug, c.change) for c in restored.changed_experiments] == [
        ("tcp-handshake", "updated")
    ]
    [row] = await fetch("SELECT status FROM experiments WHERE slug='tcp-handshake'")
    assert row.status == "published"
    assert await _ids() == ids_before


async def test_removed_concepts_deleted_unless_user_records(content_root: Path) -> None:
    def add(data: list[dict[str, Any]]) -> None:
        data.append({"slug": "thread", "name": "스레드", "prerequisites": ["process"]})
        data.append({"slug": "kernel", "name": "커널"})

    edit_yaml(content_root / "os/_concepts.yaml", add)
    await sync(content_root)
    concept_ids = (await _ids())["concepts"]
    user_id = await _insert_user()
    await execute(
        "INSERT INTO review_schedules (user_id, concept_id, next_review_at, interval_days, ease, "
        "streak) VALUES (:u, :c, now(), 1, 2.5, 0)",
        u=user_id,
        c=concept_ids["thread"],
    )

    edit_yaml(content_root / "os/_concepts.yaml", lambda data: data[:4])
    report = await sync(content_root)
    assert report.ok, [str(e) for e in report.errors]
    assert report.counts["concepts"].deleted == 1
    assert report.counts["concepts"].kept == 1
    assert report.counts["concept_prerequisites"].deleted == 1  # thread → process
    assert has_issue(report.warnings, "concepts/thread", "", "사용자 기록")
    remaining = (await _ids())["concepts"]
    assert "kernel" not in remaining
    assert remaining["thread"] == concept_ids["thread"]


async def test_only_limits_experiment_writes_to_one_building(content_root: Path) -> None:
    report = await sync(content_root, only="network")
    assert report.ok
    assert report.counts["experiments"].created == 1
    assert report.counts["buildings"].created == 3
    assert report.counts["concepts"].created == 7
    assert set((await _ids())["experiments"]) == {"tcp-handshake"}

    await sync(content_root)
    (content_root / "os/cpu-scheduling.md").unlink()
    partial = await sync(content_root, only="network")
    assert partial.ok and partial.counts["experiments"].retired == 0
    scoped = await sync(content_root, only="os")
    assert scoped.counts["experiments"].retired == 1

    # moving a file to another building is not a removal
    shutil.move(content_root / "network/tcp-handshake.md", content_root / "os/tcp-handshake.md")
    edit_front_matter(content_root / "os/tcp-handshake.md", lambda d: d.update(building="os"))
    moved = await sync(content_root, only="network")
    assert moved.ok and moved.counts["experiments"].retired == 0

    with pytest.raises(SyncUsageError):
        await sync(content_root, only="nowhere")


async def test_schema_change_bumps_type_version(content_root: Path, tmp_path: Path) -> None:
    schemas = tmp_path / "schemas"
    shutil.copytree(SCHEMA_DIR, schemas)
    await sync(content_root, schema_dir=schemas)
    panel = json.loads((schemas / "panel.json").read_text())
    panel["description"] = "changed"
    (schemas / "panel.json").write_text(json.dumps(panel))

    report = await sync(content_root, schema_dir=schemas)
    assert report.counts["experiment_types"].updated == 1
    versions = dict(await fetch("SELECT key, version FROM experiment_types"))
    assert versions["panel"] == 2
    assert versions["cpu_scheduler"] == 1


async def test_ai_generated_questions_are_left_alone(content_root: Path) -> None:
    await sync(content_root)
    exp_id = (await _ids())["experiments"]["tcp-handshake"]
    await execute(
        "INSERT INTO questions (experiment_id, key, kind, body, choices, answer, hints, "
        "explanation, source) VALUES (:e, 'ai-1', 'ox', 'b', NULL, 'true'::jsonb, "
        "'[\"a\",\"b\",\"c\"]'::jsonb, 'x', 'ai_generated')",
        e=exp_id,
    )
    edit_front_matter(content_root / "network/tcp-handshake.md", lambda d: d["quizzes"].pop())
    report = await sync(content_root, force=True)
    assert report.ok and report.counts["questions"].deleted == 1
    keys = {k for (slug, k) in (await _ids())["questions"] if slug == "tcp-handshake"}
    assert keys == {"q1", "q2", "ai-1"}

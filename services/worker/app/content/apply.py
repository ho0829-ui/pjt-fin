"""Apply a validated ContentBundle to the DB inside the caller's transaction.

Rows are matched by natural keys (slug, experiment_types.key, questions (experiment_id,
key)) and updated in place, so identity ids — and every quiz_attempts /
experiment_progress / advisor row pointing at them — survive a re-sync. The caller
commits, or rolls back on conflicts and dry runs.
"""

from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy import delete, func, insert, null, select, text, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.spec import ContentBundle, ExperimentSpec, Issue
from campus_common.models import (
    Building,
    Concept,
    ConceptPrerequisite,
    Experiment,
    ExperimentConcept,
    ExperimentType,
    GbQuestion,
    PostTag,
    Question,
    QuestionConcept,
    QuizAttempt,
    ReviewSchedule,
)

# pg_advisory_xact_lock key ("cont"): serializes CLI and stream-triggered syncs.
SYNC_LOCK_KEY = 0x636F6E74
CONTENT_SOURCE = "content"

TABLE_ORDER = (
    "experiment_types",
    "buildings",
    "concepts",
    "concept_prerequisites",
    "experiments",
    "experiment_concepts",
    "questions",
    "question_concepts",
)

T_TYPES = ExperimentType.__table__
T_BUILDINGS = Building.__table__
T_CONCEPTS = Concept.__table__
T_PREREQS = ConceptPrerequisite.__table__
T_EXPERIMENTS = Experiment.__table__
T_EXP_CONCEPTS = ExperimentConcept.__table__
T_QUESTIONS = Question.__table__
T_Q_CONCEPTS = QuestionConcept.__table__

_BUILDING_COLS = (
    "kind",
    "name",
    "status",
    "map_slot",
    "theme",
    "module_key",
    "color",
    "sort_order",
)
_EXPERIMENT_COLS = (
    "building_id",
    "type_key",
    "title",
    "config",
    "misconceptions",
    "is_flagship",
    "difficulty",
    "content",
    "sources",
    "content_path",
    "content_hash",
    "status",
    "sort_order",
)
_QUESTION_COLS = (
    "kind",
    "body",
    "choices",
    "answer",
    "hints",
    "explanation",
    "misconception",
    "verified",
    "golden_bell_ok",
)


@dataclass
class Counts:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    deleted: int = 0
    retired: int = 0
    kept: int = 0

    @property
    def changed(self) -> int:
        return self.created + self.updated + self.deleted + self.retired

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass(frozen=True)
class ChangedExperiment:
    """An experiment whose content changed — the F-TA-2 (re)embedding work list."""

    id: int
    slug: str
    building: str
    content_path: str
    content_hash: str
    change: str  # created | updated | retired

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ApplyResult:
    counts: dict[str, Counts] = field(default_factory=lambda: {t: Counts() for t in TABLE_ORDER})
    changed_experiments: list[ChangedExperiment] = field(default_factory=list)
    conflicts: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)


def _sources_json(spec: ExperimentSpec) -> list[dict[str, str]]:
    """Front matter `sources` as stored in experiments.sources (RAG attribution, F-TA-2)."""
    return [{"title": s.title, "url": s.url, "license": s.license} for s in spec.sources]


def _differs(row: Any, values: dict[str, Any], cols: tuple[str, ...]) -> bool:
    return any(getattr(row, col) != values[col] for col in cols)


async def _count(session: AsyncSession, column: Any, value: int) -> int:
    stmt = select(func.count()).where(column == value)
    return int((await session.execute(stmt)).scalar_one())


class _Applier:
    def __init__(self, session: AsyncSession, bundle: ContentBundle, force: bool) -> None:
        self.s = session
        self.bundle = bundle
        self.force = force
        self.result = ApplyResult()
        self.building_ids: dict[str, int] = {}
        self.building_slugs: dict[int, str] = {}
        self.concept_ids: dict[str, int] = {}

    def counts(self, table: str) -> Counts:
        return self.result.counts[table]

    def warn(self, path: str, field_: str, message: str) -> None:
        self.result.warnings.append(Issue(path, field_, message))

    async def run(self) -> ApplyResult:
        await self.s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SYNC_LOCK_KEY})
        await self.experiment_types()
        await self.buildings()
        existing_concepts = await self.concepts()
        await self.prerequisites()
        await self.experiments()
        await self.remove_orphan_concepts(existing_concepts)
        return self.result

    # -- experiment_types ---------------------------------------------------
    async def experiment_types(self) -> None:
        c = self.counts("experiment_types")
        rows = await self.s.execute(
            select(T_TYPES.c.key, T_TYPES.c.name, T_TYPES.c.config_schema, T_TYPES.c.version)
        )
        existing = {row.key: row for row in rows}
        for key, spec in sorted(self.bundle.types.items()):
            row = existing.get(key)
            if row is None:
                await self.s.execute(
                    insert(T_TYPES).values(
                        key=key, name=spec.name, config_schema=spec.config_schema, version=1
                    )
                )
                c.created += 1
                continue
            schema_changed = row.config_schema != spec.config_schema
            if schema_changed or row.name != spec.name:
                await self.s.execute(
                    update(T_TYPES)
                    .where(T_TYPES.c.key == key)
                    .values(
                        name=spec.name,
                        config_schema=spec.config_schema,
                        version=row.version + (1 if schema_changed else 0),
                    )
                )
                c.updated += 1
            else:
                c.unchanged += 1
        for key in sorted(existing.keys() - self.bundle.types.keys()):
            c.kept += 1
            self.warn(
                f"experiment_types/{key}", "", "스키마 파일이 없는 실험 타입입니다 (DB 행 유지)"
            )

    # -- buildings ----------------------------------------------------------
    async def buildings(self) -> None:
        c = self.counts("buildings")
        rows = await self.s.execute(
            select(
                T_BUILDINGS.c.id,
                T_BUILDINGS.c.slug,
                *(T_BUILDINGS.c[k] for k in _BUILDING_COLS),
            )
        )
        existing = {row.slug: row for row in rows}
        for spec in sorted(self.bundle.buildings.values(), key=lambda b: b.sort_order):
            values = {col: getattr(spec, col) for col in _BUILDING_COLS}
            row = existing.get(spec.slug)
            if row is None:
                new_id = (
                    await self.s.execute(
                        insert(T_BUILDINGS)
                        .values(slug=spec.slug, **values)
                        .returning(T_BUILDINGS.c.id)
                    )
                ).scalar_one()
                c.created += 1
            else:
                new_id = row.id
                if _differs(row, values, _BUILDING_COLS):
                    await self.s.execute(
                        update(T_BUILDINGS).where(T_BUILDINGS.c.id == row.id).values(**values)
                    )
                    c.updated += 1
                else:
                    c.unchanged += 1
            self.building_ids[spec.slug] = new_id
        for slug in sorted(existing.keys() - self.bundle.buildings.keys()):
            self.building_ids[slug] = existing[slug].id
            c.kept += 1
            self.warn("content/_buildings.yaml", "", f"{slug}: 파일에 없는 건물입니다 (DB 행 유지)")
        self.building_slugs = {v: k for k, v in self.building_ids.items()}

    # -- concepts -----------------------------------------------------------
    async def concepts(self) -> dict[str, Any]:
        c = self.counts("concepts")
        rows = await self.s.execute(
            select(T_CONCEPTS.c.id, T_CONCEPTS.c.slug, T_CONCEPTS.c.name, T_CONCEPTS.c.building_id)
        )
        existing = {row.slug: row for row in rows}
        for slug, spec in sorted(self.bundle.concepts.items()):
            values = {"name": spec.name, "building_id": self.building_ids[spec.building]}
            row = existing.get(slug)
            if row is None:
                new_id = (
                    await self.s.execute(
                        insert(T_CONCEPTS).values(slug=slug, **values).returning(T_CONCEPTS.c.id)
                    )
                ).scalar_one()
                c.created += 1
            else:
                new_id = row.id
                if _differs(row, values, ("name", "building_id")):
                    await self.s.execute(
                        update(T_CONCEPTS).where(T_CONCEPTS.c.id == row.id).values(**values)
                    )
                    c.updated += 1
                else:
                    c.unchanged += 1
            self.concept_ids[slug] = new_id
        return existing

    async def prerequisites(self) -> None:
        c = self.counts("concept_prerequisites")
        rows = await self.s.execute(select(T_PREREQS.c.concept_id, T_PREREQS.c.prerequisite_id))
        existing = {(r.concept_id, r.prerequisite_id) for r in rows}
        desired = {
            (self.concept_ids[spec.slug], self.concept_ids[prereq])
            for spec in self.bundle.concepts.values()
            for prereq in spec.prerequisites
        }
        stale = sorted(existing - desired)
        fresh = sorted(desired - existing)
        if stale:
            await self.s.execute(
                delete(T_PREREQS).where(
                    tuple_(T_PREREQS.c.concept_id, T_PREREQS.c.prerequisite_id).in_(stale)
                )
            )
        if fresh:
            await self.s.execute(
                insert(T_PREREQS),
                [{"concept_id": a, "prerequisite_id": b} for a, b in fresh],
            )
        c.created += len(fresh)
        c.deleted += len(stale)
        c.unchanged += len(existing & desired)

    # -- experiments --------------------------------------------------------
    def _experiment_values(self, spec: ExperimentSpec) -> dict[str, Any]:
        return {
            "building_id": self.building_ids[spec.building],
            "type_key": spec.type_key,
            "title": spec.title,
            "config": spec.config,
            "misconceptions": spec.misconceptions,
            "is_flagship": spec.is_flagship,
            "difficulty": spec.difficulty,
            "content": spec.body,
            "sources": _sources_json(spec),
            "content_path": spec.content_path,
            "content_hash": spec.content_hash,
            "status": spec.status,
            "sort_order": spec.sort_order,
        }

    async def experiments(self) -> None:
        c = self.counts("experiments")
        rows = await self.s.execute(
            select(
                T_EXPERIMENTS.c.id,
                T_EXPERIMENTS.c.slug,
                *(T_EXPERIMENTS.c[k] for k in _EXPERIMENT_COLS),
            )
        )
        existing = {row.slug: row for row in rows}
        for slug, spec in sorted(self.bundle.experiments.items()):
            row = existing.get(slug)
            if (
                row is not None
                and not self.force
                and row.content_hash == spec.content_hash
                and row.content_path == spec.content_path
                and row.status == spec.status
                # rows synced before migration 0005 have sources=[] → backfill once
                and row.sources == _sources_json(spec)
            ):
                c.unchanged += 1
                continue
            values = self._experiment_values(spec)
            change: str | None
            if row is None:
                exp_id = (
                    await self.s.execute(
                        insert(T_EXPERIMENTS)
                        .values(slug=slug, **values)
                        .returning(T_EXPERIMENTS.c.id)
                    )
                ).scalar_one()
                c.created += 1
                change = "created"
            else:
                exp_id = row.id
                if _differs(row, values, _EXPERIMENT_COLS):
                    await self.s.execute(
                        update(T_EXPERIMENTS).where(T_EXPERIMENTS.c.id == exp_id).values(**values)
                    )
                    c.updated += 1
                    change = "updated"
                else:
                    c.unchanged += 1
                    change = None
            await self.experiment_concepts(exp_id, spec)
            await self.questions(exp_id, spec)
            if change is not None:
                self.result.changed_experiments.append(
                    ChangedExperiment(
                        id=exp_id,
                        slug=slug,
                        building=spec.building,
                        content_path=spec.content_path,
                        content_hash=spec.content_hash,
                        change=change,
                    )
                )
        await self.retire_missing(existing)

    async def experiment_concepts(self, exp_id: int, spec: ExperimentSpec) -> None:
        c = self.counts("experiment_concepts")
        rows = await self.s.execute(
            select(T_EXP_CONCEPTS.c.concept_id).where(T_EXP_CONCEPTS.c.experiment_id == exp_id)
        )
        existing = {r.concept_id for r in rows}
        desired = {self.concept_ids[slug] for slug in spec.concepts}
        stale = existing - desired
        fresh = sorted(desired - existing)
        if stale:
            await self.s.execute(
                delete(T_EXP_CONCEPTS).where(
                    T_EXP_CONCEPTS.c.experiment_id == exp_id,
                    T_EXP_CONCEPTS.c.concept_id.in_(stale),
                )
            )
        if fresh:
            await self.s.execute(
                insert(T_EXP_CONCEPTS),
                [{"experiment_id": exp_id, "concept_id": cid} for cid in fresh],
            )
        c.created += len(fresh)
        c.deleted += len(stale)
        c.unchanged += len(existing & desired)

    async def questions(self, exp_id: int, spec: ExperimentSpec) -> None:
        c = self.counts("questions")
        rows = await self.s.execute(
            select(T_QUESTIONS.c.id, T_QUESTIONS.c.key, *(T_QUESTIONS.c[k] for k in _QUESTION_COLS))
            .where(T_QUESTIONS.c.experiment_id == exp_id)
            .where(T_QUESTIONS.c.source == CONTENT_SOURCE)
        )
        existing = {row.key: row for row in rows}
        verified = spec.status == "published"
        desired_links: set[tuple[int, int]] = set()
        current_ids: list[int] = []
        for quiz in spec.quizzes:
            values: dict[str, Any] = {
                "kind": quiz.kind,
                "body": quiz.body,
                "choices": quiz.choices,
                "answer": quiz.answer,
                "hints": quiz.hints,
                "explanation": quiz.explanation,
                "misconception": quiz.misconception,
                "verified": verified,
                "golden_bell_ok": quiz.golden_bell_ok,
            }
            # SQL NULL (not JSON 'null') for ox quizzes without choices
            stored = {**values, "choices": null() if quiz.choices is None else quiz.choices}
            row = existing.get(quiz.key)
            if row is None:
                qid = (
                    await self.s.execute(
                        insert(T_QUESTIONS)
                        .values(experiment_id=exp_id, key=quiz.key, source=CONTENT_SOURCE, **stored)
                        .returning(T_QUESTIONS.c.id)
                    )
                ).scalar_one()
                c.created += 1
            else:
                qid = row.id
                if _differs(row, values, _QUESTION_COLS):
                    await self.s.execute(
                        update(T_QUESTIONS).where(T_QUESTIONS.c.id == qid).values(**stored)
                    )
                    c.updated += 1
                else:
                    c.unchanged += 1
            current_ids.append(qid)
            desired_links.update((qid, self.concept_ids[slug]) for slug in quiz.concepts)

        removed = sorted(existing.keys() - {q.key for q in spec.quizzes})
        removable: list[int] = []
        for key in removed:
            qid = existing[key].id
            attempts = await _count(self.s, QuizAttempt.question_id, qid)
            golden_bell = await _count(self.s, GbQuestion.question_id, qid)
            if attempts or golden_bell:
                self.result.conflicts.append(
                    Issue(
                        spec.content_path,
                        "quizzes",
                        f"퀴즈 '{key}'를 지울 수 없습니다: 풀이 기록 {attempts}건·골든벨 출제 "
                        f"{golden_bell}건이 연결되어 있습니다. 퀴즈(id 포함)를 되살리세요",
                    )
                )
            else:
                removable.append(qid)

        await self.question_concepts(current_ids, desired_links)
        if removable:
            await self.s.execute(
                delete(T_Q_CONCEPTS).where(T_Q_CONCEPTS.c.question_id.in_(removable))
            )
            await self.s.execute(delete(T_QUESTIONS).where(T_QUESTIONS.c.id.in_(removable)))
            c.deleted += len(removable)

    async def question_concepts(
        self, question_ids: list[int], desired: set[tuple[int, int]]
    ) -> None:
        c = self.counts("question_concepts")
        if not question_ids:
            return
        rows = await self.s.execute(
            select(T_Q_CONCEPTS.c.question_id, T_Q_CONCEPTS.c.concept_id).where(
                T_Q_CONCEPTS.c.question_id.in_(question_ids)
            )
        )
        existing = {(r.question_id, r.concept_id) for r in rows}
        stale = sorted(existing - desired)
        fresh = sorted(desired - existing)
        if stale:
            await self.s.execute(
                delete(T_Q_CONCEPTS).where(
                    tuple_(T_Q_CONCEPTS.c.question_id, T_Q_CONCEPTS.c.concept_id).in_(stale)
                )
            )
        if fresh:
            await self.s.execute(
                insert(T_Q_CONCEPTS),
                [{"question_id": q, "concept_id": cid} for q, cid in fresh],
            )
        c.created += len(fresh)
        c.deleted += len(stale)
        c.unchanged += len(existing & desired)

    async def retire_missing(self, existing: dict[str, Any]) -> None:
        """Experiments whose file is gone → draft (hidden by D38), never deleted."""
        c = self.counts("experiments")
        only_id = self.building_ids.get(self.bundle.only) if self.bundle.only else None
        for slug, row in sorted(existing.items()):
            if slug in self.bundle.experiments or slug in self.bundle.all_experiment_slugs:
                continue
            if only_id is not None and row.building_id != only_id:
                continue
            if row.status == "draft":
                continue
            await self.s.execute(
                update(T_EXPERIMENTS).where(T_EXPERIMENTS.c.id == row.id).values(status="draft")
            )
            unverified = await self.s.execute(
                update(T_QUESTIONS)
                .where(T_QUESTIONS.c.experiment_id == row.id)
                .where(T_QUESTIONS.c.source == CONTENT_SOURCE)
                .where(T_QUESTIONS.c.verified.is_(True))
                .values(verified=False)
            )
            self.counts("questions").updated += unverified.rowcount or 0  # type: ignore[attr-defined]
            c.retired += 1
            self.result.changed_experiments.append(
                ChangedExperiment(
                    id=row.id,
                    slug=slug,
                    building=self.building_slugs.get(row.building_id, ""),
                    content_path=row.content_path,
                    content_hash=row.content_hash,
                    change="retired",
                )
            )
            self.warn(row.content_path, "", "파일이 없어 실험을 draft로 내렸습니다 (기록 유지)")

    # -- concepts removed from _concepts.yaml --------------------------------
    async def remove_orphan_concepts(self, existing: dict[str, Any]) -> None:
        c = self.counts("concepts")
        for slug in sorted(existing.keys() - self.bundle.concepts.keys()):
            cid = existing[slug].id
            reviews = await _count(self.s, ReviewSchedule.concept_id, cid)
            tags = await _count(self.s, PostTag.concept_id, cid)
            exp_links = await _count(self.s, ExperimentConcept.concept_id, cid)
            quiz_links = await _count(self.s, QuestionConcept.concept_id, cid)
            if reviews or tags:
                c.kept += 1
                self.warn(
                    f"concepts/{slug}",
                    "",
                    f"사용자 기록(복습 {reviews}건·라운지 태그 {tags}건)이 있어 개념 행을 남깁니다",
                )
            elif exp_links or quiz_links:
                c.kept += 1
                self.warn(
                    f"concepts/{slug}",
                    "",
                    f"아직 참조하는 실험 {exp_links}건·퀴즈 {quiz_links}건이 있어 "
                    "개념 행을 남깁니다",
                )
            else:
                await self.s.execute(delete(T_CONCEPTS).where(T_CONCEPTS.c.id == cid))
                c.deleted += 1


async def apply_bundle(
    session: AsyncSession, bundle: ContentBundle, *, force: bool = False
) -> ApplyResult:
    return await _Applier(session, bundle, force).run()

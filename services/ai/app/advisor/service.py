"""One advisor run (``POST /internal/advisor/run``, 04-api.md §2·§4, 06-ai.md §2, D44·D45).

``trigger=attempt``
1. user unknown, withdrawn or email not verified → ``skipped not_verified`` (nothing else)
2. review schedule of the question's concepts — always, whatever the daily limit or budget
   (no LLM). Once per attempt: skipped when ``advisor:reviewed:{attempt_id}`` exists, set
   after the commit (plus the ``spaced`` watermark, which also drops an older attempt that
   arrives after a newer one)
3. wrong answers only — the assignment stage:
   a. experiment not published / ``cache_toggle`` / no misconceptions → ``nothing_to_do``;
      misconception estimate (``rules``) already ``assigned`` → ``duplicate`` (checked
      before anything is spent)
   b. ``ai:budget`` reservation (TA functions; mock reserves 0 but still refuses once the
      budget is used up) → ``budget_exceeded``
   c. ``advisor:runs:{user}:{date}`` +1 (``ADVISOR_USER_DAILY_RUNS``) → ``daily_limit``
      (the reservation is given back). Taken only now, so repeated wrong answers of the
      same misconception and refused runs never use the user's daily runs; a transient
      failure afterwards gives it back (N2)
   d. mock rules or the live LLM loop → config validated with the type schema
   e. one transaction: per-user advisory lock → ``assigned`` re-check (→ ``duplicate``) →
      ``agent_runs`` + ``advisor_assignments``
   A correct answer ends after 2 with ``skipped nothing_to_do``.

``trigger=schedule`` (Worker daily job, rule based in both modes, no daily-run/budget use):
when the user has no ``assigned`` review task, one review task (``kind=review``, due at the
end of today KST) on the first published, assignable experiment with a verified question of
the earliest due concept (``next_review_at`` < tomorrow 0:00 KST). ``trigger=golden_bell`` →
nothing.

Results: ``agent_run_id`` is set only when the assignment stage ran (3d/e, or a schedule
candidate was tried). Transient failures (LLM, DB, Redis, timeouts) raise → HTTP 503; the
review update is already committed and marked, so the Worker's retry does not repeat it.
Permanent failures (content fallback config invalid too, loop exhausted) → 200 ``failed``
with an ``agent_runs`` row.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import time as dtime
from typing import Any

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.advisor import guard, live, rules, spaced
from app.advisor import repository as repo
from app.advisor.configs import validate_config
from app.advisor.repository import AttemptInfo, Misconception, QuestionContext
from app.advisor.schemas import AdvisorRunRequest, AdvisorRunResult, SkipReason
from app.advisor.steps import StepLog
from app.guard import quota
from app.llm.client import LLMClient, LLMConfigError, LLMUnavailableError, get_llm_client
from campus_common.config import Settings
from campus_common.db import get_session_factory
from campus_common.errors import AppError, ErrorCode
from campus_common.time import service_date, service_timezone, utc_now

logger = logging.getLogger(__name__)

REVIEWED_TTL_SEC = 2 * 24 * 60 * 60
# Misconception tasks are due at the end of the 3rd service day (today included, KST).
MISCONCEPTION_DUE_DAYS = 3
# Review tasks are due at the end of today (KST); the next daily job makes a new one.
REVIEW_DUE_DAYS = 1
SCHEDULE_DUE_LIMIT = 20
SCHEDULE_MAX_CANDIDATES = 2

LlmFactory = Callable[[Settings], LLMClient]


def reviewed_key(attempt_id: int) -> str:
    return f"advisor:reviewed:{attempt_id}"


def assessed_key(attempt_id: int) -> str:
    """Set once the assignment stage of this attempt reached a final decision (a task, a
    permanent failure or a duplicate), so a redelivered message — even after the user finished
    the task — does not analyse the same attempt again. Same TTL as `reviewed_key`."""
    return f"advisor:assessed:{attempt_id}"


def kst_midnight(day: date) -> datetime:
    return datetime.combine(day, dtime.min, tzinfo=service_timezone())


def due_at(days: int, now: datetime | None = None) -> datetime:
    """End (23:59:59 KST) of the ``days``-th service day, today being the 1st."""
    today = service_date(now or utc_now())
    return kst_midnight(today + timedelta(days=days)) - timedelta(seconds=1)


def bad_request(loc: str, msg: str, kind: str) -> AppError:
    return AppError(
        ErrorCode.VALIDATION_FAILED,
        400,
        "입력값을 확인해 주세요.",
        details={"errors": [{"loc": ["body", loc], "msg": msg, "type": kind}]},
    )


def _skipped(reason: SkipReason, reviews: int = 0) -> AdvisorRunResult:
    return AdvisorRunResult(
        agent_run_id=None,
        status="skipped",
        reason=reason,
        assignment_ids=[],
        reviews_updated=reviews,
        tokens=0,
    )


@dataclass(slots=True)
class Decision:
    """What the assignment stage decided (mock rules or live loop)."""

    ok: bool
    misconception: Misconception | None = None
    reason: str | None = None
    config: dict[str, Any] | None = None
    tokens: int = 0  # tokens of the LLM call that chose assign_task
    started: float | None = None


@dataclass(slots=True)
class Run:
    user_id: int
    trigger: str
    settings: Settings
    redis: Redis
    sessions: async_sessionmaker[AsyncSession]
    llm_factory: LlmFactory
    steps: StepLog = field(default_factory=StepLog)
    reviews_updated: int = 0

    def result(
        self,
        status: str,
        *,
        agent_run_id: int | None,
        reason: SkipReason | None = None,
        assignment_ids: list[int] | None = None,
    ) -> AdvisorRunResult:
        return AdvisorRunResult(
            agent_run_id=agent_run_id,
            status=status,  # type: ignore[arg-type]
            reason=reason,
            assignment_ids=assignment_ids or [],
            reviews_updated=self.reviews_updated,
            tokens=self.steps.tokens,
        )

    async def record(self, status: str) -> int:
        async with self.sessions() as session, session.begin():
            return await repo.insert_agent_run(
                session,
                user_id=self.user_id,
                trigger=self.trigger,
                steps=self.steps.steps,
                status=status,
                tokens=self.steps.tokens,
            )


async def run_advisor(
    body: AdvisorRunRequest,
    *,
    settings: Settings,
    redis: Redis,
    llm_factory: LlmFactory | None = None,
) -> AdvisorRunResult:
    if body.trigger == "attempt" and body.attempt_id is None:
        raise bad_request("attempt_id", "trigger=attempt에는 attempt_id가 필요합니다", "missing")
    sessions = get_session_factory()
    async with sessions() as session:
        user = await repo.get_user(session, body.user_id)
    if user is None or not user.verified:
        return _skipped("not_verified")
    run = Run(
        user_id=body.user_id,
        trigger=body.trigger,
        settings=settings,
        redis=redis,
        sessions=sessions,
        llm_factory=llm_factory or get_llm_client,
    )
    if body.trigger == "attempt":
        assert body.attempt_id is not None
        return await _run_attempt(run, body.attempt_id)
    if body.trigger == "schedule":
        return await _run_schedule(run)
    return _skipped("nothing_to_do")  # golden_bell: value only for now (D44)


# -- trigger=attempt ---------------------------------------------------------------------


async def _run_attempt(run: Run, attempt_id: int) -> AdvisorRunResult:
    async with run.sessions() as session:
        attempt = await repo.get_attempt(session, attempt_id)
        if attempt is None or attempt.user_id != run.user_id:
            raise bad_request("attempt_id", "이 사용자의 풀이 기록이 없습니다", "not_found")
        question = await repo.get_question_context(session, attempt.question_id)
        concept_ids = await repo.question_concept_ids(
            session, attempt.question_id, question.experiment_id
        )
    await _update_reviews(run, attempt, concept_ids)
    if attempt.is_correct:
        return run.result("skipped", agent_run_id=None, reason="nothing_to_do")
    return await _assignment_stage(run, attempt, question, concept_ids)


async def _update_reviews(run: Run, attempt: AttemptInfo, concept_ids: list[int]) -> None:
    started = time.perf_counter()
    key = reviewed_key(attempt.id)
    if not concept_ids or await run.redis.exists(key):
        run.steps.add(
            "schedule_review",
            {"concepts": len(concept_ids), "correct": attempt.is_correct},
            {"updated": 0, "already": bool(concept_ids)},
            started=started,
        )
        return
    updated = 0
    async with run.sessions() as session, session.begin():
        await repo.lock_user(session, run.user_id)
        current = await repo.get_reviews(session, run.user_id, concept_ids)
        for concept_id in concept_ids:
            prev = current.get(concept_id)
            if not spaced.should_apply(prev, attempt.created_at):
                continue
            state = spaced.next_state(
                prev,
                is_correct=attempt.is_correct,
                hint_level=attempt.hint_level,
                at=attempt.created_at,
            )
            await repo.upsert_review(session, run.user_id, concept_id, state)
            updated += 1
    await run.redis.set(key, "1", ex=REVIEWED_TTL_SEC)
    run.reviews_updated = updated
    run.steps.add(
        "schedule_review",
        {"concepts": len(concept_ids), "correct": attempt.is_correct},
        {"updated": updated, "already": False},
        started=started,
    )


async def _assignment_stage(
    run: Run, attempt: AttemptInfo, question: QuestionContext, concept_ids: list[int]
) -> AdvisorRunResult:
    started = time.perf_counter()
    if not question.assignable:
        return run.result("skipped", agent_run_id=None, reason="nothing_to_do")
    if await run.redis.exists(assessed_key(attempt.id)):
        return run.result("skipped", agent_run_id=None, reason="duplicate")
    async with run.sessions() as session:
        assigned = await repo.assigned_misconception_ids(
            session, run.user_id, question.experiment_id
        )
    pick = rules.pick_misconception(question, assigned)
    if pick.status != "ok":
        reason: SkipReason = "duplicate" if pick.status == "duplicate" else "nothing_to_do"
        return run.result("skipped", agent_run_id=None, reason=reason)
    run.steps.add(
        "get_wrong_answers",
        {"attempt_id": attempt.id},
        {
            "question_key": question.key,
            "linked_misconception_id": question.misconception_id,
            "estimate": pick.misconception.id if pick.misconception else None,
        },
        started=started,
    )

    # N2: the daily run is taken only after duplicate / nothing_to_do / budget passed, and
    # given back when the stage ends in a transient failure (same pattern as `ai:usage`).
    settings, redis = run.settings, run.redis
    day = quota.today()
    client: LLMClient | None = None
    reservation: quota.BudgetReservation | None = None
    taken = finished = False
    decision: Decision | None = None
    try:
        ctx: live.LiveContext | None = None
        estimate = 0
        if settings.llm_mode == "live":
            try:
                client = run.llm_factory(settings)
            except LLMConfigError:
                raise LLMUnavailableError() from None  # names are in the log, not the reply
            ctx = live.LiveContext(
                user_id=run.user_id,
                attempt=attempt,
                question=question,
                concept_ids=concept_ids,
                options=[m for m in question.misconceptions if m.id not in assigned],
            )
            estimate = live.budget_estimate(ctx)
        reservation = await quota.reserve_budget(redis, settings, estimate, day)
        if reservation is None:
            return run.result("skipped", agent_run_id=None, reason="budget_exceeded")
        if not await guard.take_daily_run(
            redis, run.user_id, settings.advisor_user_daily_runs, day
        ):
            return run.result("skipped", agent_run_id=None, reason="daily_limit")
        taken = True
        if client is not None and ctx is not None:
            decision = await _decide_live(run, client, ctx)
        else:
            assert pick.misconception is not None
            decision = _decide_mock(run, attempt, question, pick.misconception)
        finished = True
    finally:
        if reservation is not None:  # real tokens; 0 = full refund (daily limit, failure)
            # + the assign_task call, whose step is written with the assignment id later
            used = run.steps.tokens + (decision.tokens if decision is not None else 0)
            await quota.settle_budget(redis, reservation, used)
        if client is not None:
            await client.aclose()
        if taken and not finished:  # transient failure (503): give the run back
            await guard.refund_daily_run(redis, run.user_id, day)
    assert decision is not None
    result = await _save_misconception(run, question, decision)
    await redis.set(assessed_key(attempt.id), "1", ex=REVIEWED_TTL_SEC)
    return result


def _decide_mock(
    run: Run, attempt: AttemptInfo, question: QuestionContext, chosen: Misconception
) -> Decision:
    if run.settings.llm_mock_scenario == "error":
        raise LLMUnavailableError()  # same 503 path as a live outage (06-ai.md §0)
    started = time.perf_counter()
    errors = validate_config(question.config_schema, chosen.config)
    run.steps.add(
        "build_simulator_config",
        {"misconception_id": chosen.id, "source": "content"},
        {"valid": not errors, "errors": len(errors)},
        started=started,
    )
    if errors:
        return Decision(ok=False, misconception=chosen)
    return Decision(
        ok=True,
        misconception=chosen,
        reason=rules.misconception_reason(question.key, attempt.answer, chosen),
        config=chosen.config,
        started=time.perf_counter(),
    )


async def _decide_live(run: Run, client: LLMClient, ctx: live.LiveContext) -> Decision:
    outcome = await live.run_loop(client, ctx, run.steps, run.sessions)
    if outcome.status != "assign":
        if outcome.status == "exhausted":
            run.steps.add("assign_task", {}, {"exhausted": True})
        return Decision(ok=False, misconception=outcome.misconception)
    return Decision(
        ok=True,
        misconception=outcome.misconception,
        reason=outcome.reason,
        config=outcome.config,
        tokens=outcome.assign_tokens,
        started=outcome.assign_started,
    )


async def _save_misconception(
    run: Run, question: QuestionContext, decision: Decision
) -> AdvisorRunResult:
    if not decision.ok:
        return run.result("failed", agent_run_id=await run.record("failed"))
    chosen = decision.misconception
    assert chosen is not None and decision.config is not None and decision.reason is not None
    async with run.sessions() as session, session.begin():
        await repo.lock_user(session, run.user_id)
        if await repo.has_assigned(session, run.user_id, question.experiment_id, chosen.id):
            run.steps.add(
                "assign_task",
                {"misconception_id": chosen.id},
                {"duplicate": True},
                tokens=decision.tokens,
                started=decision.started,
            )
            run_id = await repo.insert_agent_run(
                session,
                user_id=run.user_id,
                trigger=run.trigger,
                steps=run.steps.steps,
                status="skipped",
                tokens=run.steps.tokens,
            )
            return run.result("skipped", agent_run_id=run_id, reason="duplicate")
        run_id = await repo.insert_agent_run(
            session,
            user_id=run.user_id,
            trigger=run.trigger,
            steps=[],
            status="completed",
            tokens=0,
        )
        assignment_id = await repo.insert_assignment(
            session,
            user_id=run.user_id,
            experiment_id=question.experiment_id,
            kind=repo.KIND_MISCONCEPTION,
            simulator_config=decision.config,
            misconception_id=chosen.id,
            misconception=chosen.text,
            reason=decision.reason,
            due_at=due_at(MISCONCEPTION_DUE_DAYS),
            agent_run_id=run_id,
        )
        run.steps.add(
            "assign_task",
            {"misconception_id": chosen.id, "kind": repo.KIND_MISCONCEPTION},
            {"assignment_id": assignment_id},
            tokens=decision.tokens,
            started=decision.started,
        )
        await repo.update_agent_run(session, run_id, run.steps.steps, run.steps.tokens)
    return run.result("completed", agent_run_id=run_id, assignment_ids=[assignment_id])


# -- trigger=schedule --------------------------------------------------------------------


async def _run_schedule(run: Run) -> AdvisorRunResult:
    started = time.perf_counter()
    now = utc_now()
    before = kst_midnight(service_date(now) + timedelta(days=1))
    async with run.sessions() as session:
        due = await repo.due_concepts(session, run.user_id, before, SCHEDULE_DUE_LIMIT)
        run.steps.add(
            "get_learning_history",
            {"due_before": "tomorrow_kst"},
            {"due_concepts": len(due)},
            started=started,
        )
        if not due:
            return run.result("skipped", agent_run_id=None, reason="nothing_to_do")
        started = time.perf_counter()
        experiments = await repo.review_experiments(session, [d.concept_id for d in due])
        run.steps.add(
            "search_experiments",
            {"concepts": len(due)},
            {"experiments": len(experiments)},
            started=started,
        )
    if not experiments:
        return run.result("skipped", agent_run_id=None, reason="nothing_to_do")
    names = {d.concept_id: d.name for d in due}

    async with run.sessions() as session, session.begin():
        await repo.lock_user(session, run.user_id)
        # One open review task per user: a second call the same day (the Worker's retry
        # pass) is a duplicate; yesterday's task was expired by the job before this call.
        if await repo.has_open_review(session, run.user_id):
            return run.result("skipped", agent_run_id=None, reason="duplicate")
        fresh: list[repo.ReviewExperiment] = []
        for exp in experiments:
            if all(f.experiment_id != exp.experiment_id for f in fresh):
                fresh.append(exp)
            if len(fresh) >= SCHEDULE_MAX_CANDIDATES:
                break
        for exp in fresh:
            started = time.perf_counter()
            errors = validate_config(exp.config_schema, exp.config)
            run.steps.add(
                "build_simulator_config",
                {"experiment_id": exp.experiment_id, "source": "experiment"},
                {"valid": not errors, "errors": len(errors)},
                started=started,
            )
            if errors:
                continue
            run_id = await repo.insert_agent_run(
                session,
                user_id=run.user_id,
                trigger=run.trigger,
                steps=[],
                status="completed",
                tokens=0,
            )
            started = time.perf_counter()
            assignment_id = await repo.insert_assignment(
                session,
                user_id=run.user_id,
                experiment_id=exp.experiment_id,
                kind=repo.KIND_REVIEW,
                simulator_config=exp.config,
                misconception_id=None,
                misconception=None,
                reason=rules.review_reason(names[exp.concept_id]),
                due_at=due_at(REVIEW_DUE_DAYS, now),
                agent_run_id=run_id,
            )
            run.steps.add(
                "assign_task",
                {"experiment_id": exp.experiment_id, "kind": repo.KIND_REVIEW},
                {"assignment_id": assignment_id},
                started=started,
            )
            await repo.update_agent_run(session, run_id, run.steps.steps, run.steps.tokens)
            return run.result("completed", agent_run_id=run_id, assignment_ids=[assignment_id])
        run_id = await repo.insert_agent_run(
            session,
            user_id=run.user_id,
            trigger=run.trigger,
            steps=run.steps.steps,
            status="failed",
            tokens=0,
        )
    return run.result("failed", agent_run_id=run_id)

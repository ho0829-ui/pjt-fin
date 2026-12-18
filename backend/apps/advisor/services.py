"""Advisor domain services: SM-2 updates, misconception assignment, maintenance, and API reads."""

from __future__ import annotations

import contextlib
import logging
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as dtime
from typing import Any

from django.apps import apps as django_apps
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Case, IntegerField, Value, When

from apps.accounts.models import User
from apps.advisor import agent, sm2
from apps.advisor.configs import ASSIGNABLE_EXPERIMENT_TYPES, merge_config, validate_config
from apps.advisor.models import (
    AgentRun,
    AgentRunStatus,
    AgentRunTrigger,
    Assignment,
    AssignmentKind,
    AssignmentStatus,
    ReviewSchedule,
)
from apps.assistant.guards import is_budget_exceeded
from apps.common.exceptions import ApiError, ErrorCode, NotFound
from apps.common.redis import get_redis, rkey
from apps.common.tasks import record_dlq
from apps.common.time import service_date, service_timezone, utc_now
from apps.labs.models import ExperimentConcept, ExperimentStatus, ExperimentTypeKey
from apps.quizzes.models import (
    AttemptContext,
    Question,
    QuestionConcept,
    QuestionSource,
    QuizAttempt,
)

logger = logging.getLogger(__name__)

ADVISOR_RUN_TASK_NAME = "advisor.run_for_attempt"
ADVISOR_DAILY_MAINTENANCE_TASK_NAME = "advisor.daily_maintenance"

REVIEWED_CLAIM_TTL_SEC = 10 * 60
REVIEWED_TTL_SEC = 2 * 24 * 60 * 60
DAILY_RUNS_TTL_SEC = 2 * 24 * 60 * 60
MISCONCEPTION_DUE_DAYS = 3
CHOSEN_ANSWER_MAX_CHARS = 50

ASSIGNMENT_DETAIL_QUESTIONS_LIMIT = 5
TODAY_REVIEWS_LIMIT = 100
REVIEW_EXPERIMENTS_LIMIT = 3
REVIEW_QUESTIONS_LIMIT = 3

# Atomic take: INCR; set 2-day TTL if new; undo and refuse if count > limit.
_TAKE_DAILY_RUN_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if redis.call('TTL', KEYS[1]) < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[2])
end
if count > tonumber(ARGV[1]) then
  count = redis.call('DECR', KEYS[1])
  return {0, count}
end
return {1, count}
"""

# Atomic refund: DECR clamped at 0.
_REFUND_DAILY_RUN_SCRIPT = """
local count = tonumber(redis.call('GET', KEYS[1]) or '0')
if count > 0 then
  return redis.call('DECR', KEYS[1])
end
return count
"""


@dataclass(frozen=True, slots=True)
class AttemptRunResult:
    status: str
    reason: str = ""
    agent_run_id: int | None = None
    assignment_id: int | None = None
    reviews_updated: int = 0
    tokens: int = 0


@dataclass(frozen=True, slots=True)
class DailyMaintenanceResult:
    expired_assignments: int
    semcache_deleted: int
    semcache_skipped: bool


def reviewed_key(attempt_id: int) -> str:
    return rkey("advisor", "reviewed", attempt_id)


def daily_runs_key(user_id: int, day: date | None = None) -> str:
    target_day = service_date() if day is None else day
    return rkey("advisor", "runs", user_id, target_day.strftime("%Y%m%d"))


def take_daily_run(
    user_id: int,
    *,
    limit: int | None = None,
    day: date | None = None,
) -> date | None:
    """Atomically reserve 1 daily advisor assignment run slot (KST service date)."""
    resolved_limit = int(settings.ADVISOR_USER_DAILY_RUNS) if limit is None else int(limit)
    if resolved_limit <= 0:
        return None
    target_day = service_date() if day is None else day
    allowed, _count = get_redis().eval(
        _TAKE_DAILY_RUN_SCRIPT,
        1,
        daily_runs_key(user_id, day=target_day),
        str(resolved_limit),
        str(DAILY_RUNS_TTL_SEC),
    )
    return target_day if int(allowed) else None


def refund_daily_run(user_id: int, *, day: date | None = None) -> int:
    """Refund 1 daily advisor run slot (clamped at 0) on transient failure or 429 budget refusal."""
    remaining = get_redis().eval(
        _REFUND_DAILY_RUN_SCRIPT,
        1,
        daily_runs_key(user_id, day=day),
    )
    return max(0, int(remaining))


def daily_runs_used(user_id: int, *, day: date | None = None) -> int:
    raw = get_redis().get(daily_runs_key(user_id, day=day))
    return max(0, int(raw)) if raw else 0


def kst_midnight(day: date) -> datetime:
    return datetime.combine(day, dtime.min, tzinfo=service_timezone())


def due_at_for_days(days: int, now: datetime | None = None) -> datetime:
    """End (23:59:59 KST) of the ``days``-th KST service day (today = 1st day)."""
    today = service_date(utc_now() if now is None else now)
    return kst_midnight(today + timedelta(days=days)) - timedelta(seconds=1)


def _format_answer_label(answer: Any) -> str | None:
    if isinstance(answer, bool):
        return "O" if answer else "X"
    if isinstance(answer, str) and answer.strip():
        text = " ".join(answer.split())
        if len(text) > CHOSEN_ANSWER_MAX_CHARS:
            return text[:CHOSEN_ANSWER_MAX_CHARS] + "…"
        return text
    return None


def build_misconception_reason(
    question_key: str,
    answer: Any,
    misconception_text: str | None,
) -> str:
    """Build banner text for an assignment (always includes misconception text when present)."""
    label = _format_answer_label(answer)
    if label:
        head = f"{question_key}에서 '{label}'을(를) 골랐어요."
    else:
        head = f"{question_key}를 틀렸어요."
    if misconception_text:
        return (
            f"{head} '{misconception_text}'라고 생각했다면, "
            "이 설정으로 시뮬레이터를 직접 돌려 보며 정말 그런지 확인해 봐요."
        )
    return f"{head} 이 설정으로 시뮬레이터를 직접 돌려 보며 동작을 확인해 봐요."


def _question_concept_ids(question: Question) -> list[int]:
    direct = list(
        QuestionConcept.objects.filter(question_id=question.id)
        .values_list("concept_id", flat=True)
        .distinct()
    )
    if direct:
        return sorted(direct)
    fallback = list(
        ExperimentConcept.objects.filter(experiment_id=question.experiment_id)
        .values_list("concept_id", flat=True)
        .distinct()
    )
    return sorted(fallback)


def _update_reviews_for_attempt(
    attempt: QuizAttempt,
    concept_ids: list[int],
    steps: agent.StepLog,
) -> int:
    """Run SM-2 review update once per attempt_id using Redis SET NX (D45)."""
    started = time.perf_counter()
    if not concept_ids:
        steps.add(
            "schedule_review",
            {"attempt_id": attempt.id, "concepts": 0, "is_correct": attempt.is_correct},
            {"updated": 0, "already": False},
            started=started,
        )
        return 0

    redis_client = get_redis()
    key = reviewed_key(attempt.id)
    claimed = bool(redis_client.set(key, "1", nx=True, ex=REVIEWED_CLAIM_TTL_SEC))
    if not claimed:
        steps.add(
            "schedule_review",
            {
                "attempt_id": attempt.id,
                "concepts": len(concept_ids),
                "is_correct": attempt.is_correct,
            },
            {"updated": 0, "already": True},
            started=started,
        )
        return 0

    updated = 0
    try:
        with transaction.atomic():
            User.objects.select_for_update().filter(pk=attempt.user_id).first()
            existing = {
                row.concept_id: row
                for row in ReviewSchedule.objects.select_for_update().filter(
                    user_id=attempt.user_id,
                    concept_id__in=concept_ids,
                )
            }
            for concept_id in concept_ids:
                row = existing.get(concept_id)
                prev = (
                    sm2.ReviewState(
                        interval_days=row.interval_days,
                        ease=row.ease,
                        streak=row.streak,
                        next_review_at=row.next_review_at,
                    )
                    if row is not None
                    else None
                )
                if not sm2.should_apply(prev, attempt.created_at):
                    continue
                nxt = sm2.next_state(
                    prev,
                    is_correct=attempt.is_correct,
                    hint_level=attempt.hint_level,
                    at=attempt.created_at,
                )
                if row is None:
                    ReviewSchedule.objects.create(
                        user_id=attempt.user_id,
                        concept_id=concept_id,
                        next_review_at=nxt.next_review_at,
                        interval_days=nxt.interval_days,
                        ease=nxt.ease,
                        streak=nxt.streak,
                    )
                else:
                    row.next_review_at = nxt.next_review_at
                    row.interval_days = nxt.interval_days
                    row.ease = nxt.ease
                    row.streak = nxt.streak
                    row.save(
                        update_fields=[
                            "next_review_at",
                            "interval_days",
                            "ease",
                            "streak",
                            "updated_at",
                        ]
                    )
                updated += 1
    except Exception:
        # Release SET NX lock so a transient DB retry can still apply SM-2.
        with contextlib.suppress(Exception):
            redis_client.delete(key)
        raise

    # Extend claim key to 2-day completion marker after DB commit succeeds (03-database §Redis).
    redis_client.set(key, "1", ex=REVIEWED_TTL_SEC)

    steps.add(
        "schedule_review",
        {
            "attempt_id": attempt.id,
            "concepts": len(concept_ids),
            "is_correct": attempt.is_correct,
        },
        {"updated": updated, "already": False},
        started=started,
    )
    return updated


def _record_run(
    *,
    user_id: int,
    status: str,
    reason: str,
    steps: agent.StepLog,
    trigger: str = AgentRunTrigger.ATTEMPT,
) -> AgentRun:
    return AgentRun.objects.create(
        user_id=user_id,
        trigger=trigger,
        steps=steps.steps,
        status=status,
        reason=reason,
        tokens=steps.tokens,
    )


def _has_active_duplicate(
    *,
    user_id: int,
    experiment_id: int,
    misconception_id: str | None,
) -> bool:
    if misconception_id is not None:
        return Assignment.objects.filter(
            user_id=user_id,
            experiment_id=experiment_id,
            misconception_id=misconception_id,
            status=AssignmentStatus.ASSIGNED,
        ).exists()
    return Assignment.objects.filter(
        user_id=user_id,
        experiment_id=experiment_id,
        kind=AssignmentKind.MISCONCEPTION_LAB,
        misconception_id__isnull=True,
        status=AssignmentStatus.ASSIGNED,
    ).exists()


def _persist_assignment(
    *,
    user_id: int,
    experiment_id: int,
    misconception_id: str | None,
    misconception_text: str | None,
    reason: str,
    simulator_config: dict[str, Any],
    steps: agent.StepLog,
    reviews_updated: int,
) -> AttemptRunResult:
    try:
        with transaction.atomic():
            User.objects.select_for_update().filter(pk=user_id).first()
            if _has_active_duplicate(
                user_id=user_id,
                experiment_id=experiment_id,
                misconception_id=misconception_id,
            ):
                steps.add(
                    "assign_task",
                    {"misconception_id": misconception_id},
                    {"duplicate": True},
                )
                run = _record_run(
                    user_id=user_id,
                    status=AgentRunStatus.SKIPPED,
                    reason="duplicate",
                    steps=steps,
                )
                return AttemptRunResult(
                    status=AgentRunStatus.SKIPPED,
                    reason="duplicate",
                    agent_run_id=run.id,
                    reviews_updated=reviews_updated,
                    tokens=steps.tokens,
                )

            run = AgentRun.objects.create(
                user_id=user_id,
                trigger=AgentRunTrigger.ATTEMPT,
                steps=steps.steps,
                status=AgentRunStatus.COMPLETED,
                reason="",
                tokens=steps.tokens,
            )
            assignment = Assignment.objects.create(
                user_id=user_id,
                experiment_id=experiment_id,
                kind=AssignmentKind.MISCONCEPTION_LAB,
                simulator_config=simulator_config,
                misconception_id=misconception_id,
                misconception=misconception_text,
                reason=reason,
                status=AssignmentStatus.ASSIGNED,
                due_at=due_at_for_days(MISCONCEPTION_DUE_DAYS),
                agent_run=run,
            )
            steps.add(
                "assign_task",
                {"misconception_id": misconception_id, "kind": AssignmentKind.MISCONCEPTION_LAB},
                {"assignment_id": assignment.id},
            )
            run.steps = steps.steps
            run.tokens = steps.tokens
            run.save(update_fields=["steps", "tokens", "updated_at"])
            return AttemptRunResult(
                status=AgentRunStatus.COMPLETED,
                agent_run_id=run.id,
                assignment_id=assignment.id,
                reviews_updated=reviews_updated,
                tokens=steps.tokens,
            )
    except IntegrityError:
        steps.add("assign_task", {"misconception_id": misconception_id}, {"duplicate": True})
        run = _record_run(
            user_id=user_id,
            status=AgentRunStatus.SKIPPED,
            reason="duplicate",
            steps=steps,
        )
        return AttemptRunResult(
            status=AgentRunStatus.SKIPPED,
            reason="duplicate",
            agent_run_id=run.id,
            reviews_updated=reviews_updated,
            tokens=steps.tokens,
        )


def run_for_attempt(
    attempt_id: int,
    *,
    failure_info: dict[str, int] | None = None,
) -> AttemptRunResult:
    """Process one quiz attempt per 06-ai.md §2 and D45/D62."""
    attempt = (
        QuizAttempt.objects.select_related(
            "user",
            "question",
            "question__experiment",
            "question__experiment__type",
            "question__experiment__building",
        )
        .filter(pk=attempt_id)
        .first()
    )
    if attempt is None:
        logger.warning("advisor.run_for_attempt skipped: attempt_id=%s not found", attempt_id)
        return AttemptRunResult(status=AgentRunStatus.SKIPPED, reason="attempt_not_found")

    user = attempt.user
    steps = agent.StepLog()

    # (1) Skip unverified or inactive/withdrawn users.
    if not user.is_active or user.deleted_at is not None or user.email_verified_at is None:
        run = _record_run(
            user_id=user.id,
            status=AgentRunStatus.SKIPPED,
            reason="not_verified",
            steps=steps,
        )
        return AttemptRunResult(
            status=AgentRunStatus.SKIPPED,
            reason="not_verified",
            agent_run_id=run.id,
        )

    question = attempt.question
    experiment = question.experiment
    concept_ids = _question_concept_ids(question)

    # (2) Always update SM-2 review schedules regardless of daily limit or AI budget (no LLM).
    reviews_updated = _update_reviews_for_attempt(attempt, concept_ids, steps)

    # Correct answers finish after SM-2 review update.
    if attempt.is_correct:
        run = _record_run(
            user_id=user.id,
            status=AgentRunStatus.SKIPPED,
            reason="correct_answer",
            steps=steps,
        )
        return AttemptRunResult(
            status=AgentRunStatus.SKIPPED,
            reason="correct_answer",
            agent_run_id=run.id,
            reviews_updated=reviews_updated,
        )

    # (3) Wrong answers -> misconception analysis & assignment.
    if (
        experiment.type_id == ExperimentTypeKey.CACHE_TOGGLE
        or experiment.type_id not in ASSIGNABLE_EXPERIMENT_TYPES
    ):
        run = _record_run(
            user_id=user.id,
            status=AgentRunStatus.SKIPPED,
            reason="cache_toggle_excluded",
            steps=steps,
        )
        return AttemptRunResult(
            status=AgentRunStatus.SKIPPED,
            reason="cache_toggle_excluded",
            agent_run_id=run.id,
            reviews_updated=reviews_updated,
        )

    if experiment.status != ExperimentStatus.PUBLISHED:
        run = _record_run(
            user_id=user.id,
            status=AgentRunStatus.SKIPPED,
            reason="not_published",
            steps=steps,
        )
        return AttemptRunResult(
            status=AgentRunStatus.SKIPPED,
            reason="not_published",
            agent_run_id=run.id,
            reviews_updated=reviews_updated,
        )

    parsed_misconceptions = agent.parse_experiment_misconceptions(experiment.misconceptions)
    misconceptions_by_id = {m.id: m for m in parsed_misconceptions}
    linked_misc = (
        misconceptions_by_id.get(question.misconception)
        if isinstance(question.misconception, str) and question.misconception
        else None
    )

    assigned_misc_ids = set(
        Assignment.objects.filter(
            user_id=user.id,
            experiment_id=experiment.id,
            status=AssignmentStatus.ASSIGNED,
            misconception_id__isnull=False,
        ).values_list("misconception_id", flat=True)
    )

    # Duplicate pre-check before touching budget or daily runs.
    if linked_misc is not None:
        if linked_misc.id in assigned_misc_ids:
            run = _record_run(
                user_id=user.id,
                status=AgentRunStatus.SKIPPED,
                reason="duplicate",
                steps=steps,
            )
            return AttemptRunResult(
                status=AgentRunStatus.SKIPPED,
                reason="duplicate",
                agent_run_id=run.id,
                reviews_updated=reviews_updated,
            )
        available_misconceptions = [linked_misc]
    else:
        available_misconceptions = [
            m for m in parsed_misconceptions if m.id not in assigned_misc_ids
        ]
        if parsed_misconceptions and not available_misconceptions:
            run = _record_run(
                user_id=user.id,
                status=AgentRunStatus.SKIPPED,
                reason="duplicate",
                steps=steps,
            )
            return AttemptRunResult(
                status=AgentRunStatus.SKIPPED,
                reason="duplicate",
                agent_run_id=run.id,
                reviews_updated=reviews_updated,
            )
        if not parsed_misconceptions and _has_active_duplicate(
            user_id=user.id,
            experiment_id=experiment.id,
            misconception_id=None,
        ):
            run = _record_run(
                user_id=user.id,
                status=AgentRunStatus.SKIPPED,
                reason="duplicate",
                steps=steps,
            )
            return AttemptRunResult(
                status=AgentRunStatus.SKIPPED,
                reason="duplicate",
                agent_run_id=run.id,
                reviews_updated=reviews_updated,
            )

    steps.add(
        "get_wrong_answers",
        {"attempt_id": attempt.id},
        {
            "question_key": question.key,
            "linked_misconception_id": linked_misc.id if linked_misc else None,
        },
    )

    # Mock mode is rule-based only (06-ai.md §0): skip before consuming a daily slot or calling LLM.
    if linked_misc is None and settings.LLM_MODE == "mock":
        run = _record_run(
            user_id=user.id,
            status=AgentRunStatus.SKIPPED,
            reason="mock_no_misconception",
            steps=steps,
        )
        return AttemptRunResult(
            status=AgentRunStatus.SKIPPED,
            reason="mock_no_misconception",
            agent_run_id=run.id,
            reviews_updated=reviews_updated,
        )

    today = service_date()
    if is_budget_exceeded(day=today):
        run = _record_run(
            user_id=user.id,
            status=AgentRunStatus.SKIPPED,
            reason="budget_exceeded",
            steps=steps,
        )
        return AttemptRunResult(
            status=AgentRunStatus.SKIPPED,
            reason="budget_exceeded",
            agent_run_id=run.id,
            reviews_updated=reviews_updated,
        )

    taken_day = take_daily_run(user.id, day=today)
    if taken_day is None:
        run = _record_run(
            user_id=user.id,
            status=AgentRunStatus.SKIPPED,
            reason="daily_limit",
            steps=steps,
        )
        return AttemptRunResult(
            status=AgentRunStatus.SKIPPED,
            reason="daily_limit",
            agent_run_id=run.id,
            reviews_updated=reviews_updated,
        )

    config_schema = (
        experiment.type.config_schema if isinstance(experiment.type.config_schema, dict) else {}
    )
    base_config = experiment.config if isinstance(experiment.config, dict) else {}

    try:
        if linked_misc is not None:
            # Rule-based path: merge misconception config onto base config; NO LLM needed.
            started = time.perf_counter()
            merged = merge_config(base_config, linked_misc.config)
            errors = validate_config(config_schema, merged)
            steps.add(
                "build_simulator_config",
                {"source": "misconception", "misconception_id": linked_misc.id},
                {"valid": not errors, "errors": len(errors)},
                started=started,
            )
            if errors:
                fb_started = time.perf_counter()
                fb_errors = validate_config(config_schema, base_config)
                steps.add(
                    "build_simulator_config",
                    {"source": "fallback_base_config", "misconception_id": linked_misc.id},
                    {"valid": not fb_errors, "errors": len(fb_errors)},
                    started=fb_started,
                )
                if fb_errors:
                    run = _record_run(
                        user_id=user.id,
                        status=AgentRunStatus.FAILED,
                        reason="invalid_config",
                        steps=steps,
                    )
                    record_dlq(
                        ADVISOR_RUN_TASK_NAME,
                        {"attempt_id": attempt_id},
                        "invalid_config",
                    )
                    return AttemptRunResult(
                        status=AgentRunStatus.FAILED,
                        reason="invalid_config",
                        agent_run_id=run.id,
                        reviews_updated=reviews_updated,
                        tokens=steps.tokens,
                    )
                final_config = dict(base_config)
            else:
                final_config = merged

            return _persist_assignment(
                user_id=user.id,
                experiment_id=experiment.id,
                misconception_id=linked_misc.id,
                misconception_text=linked_misc.text,
                reason=build_misconception_reason(question.key, attempt.answer, linked_misc.text),
                simulator_config=final_config,
                steps=steps,
                reviews_updated=reviews_updated,
            )

        # LLM path: only when no linked misconception exists on the question.
        ctx = agent.AgentContext(
            user_id=user.id,
            attempt=attempt,
            question=question,
            experiment=experiment,
            config_schema=config_schema,
            concept_ids=concept_ids,
            available_misconceptions=available_misconceptions,
        )
        try:
            outcome = agent.run_agent_loop(ctx, steps)
        except ApiError as exc:
            if exc.code == ErrorCode.AI_BUDGET_EXCEEDED:
                refund_daily_run(user.id, day=taken_day)
                taken_day = None
                run = _record_run(
                    user_id=user.id,
                    status=AgentRunStatus.SKIPPED,
                    reason="budget_exceeded",
                    steps=steps,
                )
                return AttemptRunResult(
                    status=AgentRunStatus.SKIPPED,
                    reason="budget_exceeded",
                    agent_run_id=run.id,
                    reviews_updated=reviews_updated,
                    tokens=steps.tokens,
                )
            raise

        if outcome.status != "assign" or outcome.config is None or outcome.reason is None:
            fail_reason = outcome.status
            run = _record_run(
                user_id=user.id,
                status=AgentRunStatus.FAILED,
                reason=fail_reason,
                steps=steps,
            )
            record_dlq(
                ADVISOR_RUN_TASK_NAME,
                {"attempt_id": attempt_id},
                fail_reason,
            )
            return AttemptRunResult(
                status=AgentRunStatus.FAILED,
                reason=fail_reason,
                agent_run_id=run.id,
                reviews_updated=reviews_updated,
                tokens=steps.tokens,
            )

        return _persist_assignment(
            user_id=user.id,
            experiment_id=experiment.id,
            misconception_id=outcome.misconception_id,
            misconception_text=outcome.misconception_text,
            reason=outcome.reason,
            simulator_config=outcome.config,
            steps=steps,
            reviews_updated=reviews_updated,
        )
    except Exception:
        if failure_info is not None:
            failure_info["step_count"] = len(steps.steps)
            failure_info["tokens"] = steps.tokens
        if taken_day is not None:
            with contextlib.suppress(Exception):
                refund_daily_run(user.id, day=taken_day)
        raise


def record_attempt_task_failure(
    attempt_id: int,
    error_reason: str,
    *,
    step_count: int = 0,
    tokens: int = 0,
) -> None:
    """Best-effort AgentRun failure record when Celery retries are exhausted."""
    attempt = QuizAttempt.objects.only("user_id").filter(pk=attempt_id).first()
    if attempt is None:
        return
    safe_reason = error_reason[:64]
    safe_steps = max(0, int(step_count))
    safe_tokens = max(0, int(tokens))
    AgentRun.objects.create(
        user_id=attempt.user_id,
        trigger=AgentRunTrigger.ATTEMPT,
        steps=[
            {
                "step": 1,
                "tool": "task_failure",
                "input": {},
                "output": {"steps_completed": safe_steps, "reason": safe_reason},
                "tokens": safe_tokens,
                "ms": 0,
            }
        ],
        status=AgentRunStatus.FAILED,
        reason=safe_reason,
        tokens=safe_tokens,
    )


def run_daily_maintenance(*, now: datetime | None = None) -> DailyMaintenanceResult:
    """Expire overdue assigned assignments and purge expired SemanticCache rows if model exists."""
    current_time = utc_now() if now is None else now
    expired_assignments = Assignment.objects.filter(
        status=AssignmentStatus.ASSIGNED,
        due_at__isnull=False,
        due_at__lt=current_time,
    ).update(status=AssignmentStatus.EXPIRED, updated_at=current_time)

    semcache_deleted = 0
    semcache_skipped = False
    try:
        semcache_model = django_apps.get_model("assistant", "SemanticCache")
    except LookupError:
        semcache_skipped = True
    else:
        deleted_count, _ = semcache_model.objects.filter(expires_at__lt=current_time).delete()
        semcache_deleted = int(deleted_count)

    logger.info(
        "advisor.daily_maintenance finished expired=%d semcache_deleted=%d semcache_skipped=%s",
        expired_assignments,
        semcache_deleted,
        semcache_skipped,
    )
    return DailyMaintenanceResult(
        expired_assignments=expired_assignments,
        semcache_deleted=semcache_deleted,
        semcache_skipped=semcache_skipped,
    )


# -- API query & mutation services ---------------------------------------------------------


def _assignment_questions(assignment: Assignment) -> list[Question]:
    if assignment.experiment.status != ExperimentStatus.PUBLISHED:
        return []
    base_qs = Question.objects.filter(
        experiment_id=assignment.experiment_id,
        verified=True,
    )
    if assignment.misconception_id:
        matched = list(
            base_qs.filter(misconception=assignment.misconception_id).order_by("id")[
                :ASSIGNMENT_DETAIL_QUESTIONS_LIMIT
            ]
        )
        if matched:
            return matched
    return list(
        base_qs.annotate(
            _src_rank=Case(
                When(source=QuestionSource.CONTENT, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        ).order_by("_src_rank", "id")[:ASSIGNMENT_DETAIL_QUESTIONS_LIMIT]
    )


def get_assignment_detail(*, user: User, assignment_id: int) -> dict[str, Any]:
    assignment = (
        Assignment.objects.select_related("experiment", "experiment__building")
        .filter(pk=assignment_id, user=user, experiment__status=ExperimentStatus.PUBLISHED)
        .first()
    )
    if assignment is None:
        raise NotFound(message="과제를 찾을 수 없어요.")
    questions = _assignment_questions(assignment)
    return {
        "assignment": assignment,
        "questions": [
            {
                "id": q.id,
                "key": q.key,
                "kind": q.kind,
                "body": q.body,
                "choices": q.choices,
                "context": AttemptContext.ADVISOR.value,
            }
            for q in questions
        ],
    }


def mark_assignment_done(*, user: User, assignment_id: int) -> Assignment:
    with transaction.atomic():
        assignment = (
            Assignment.objects.select_for_update()
            .select_related("experiment", "experiment__building")
            .filter(pk=assignment_id, user=user, experiment__status=ExperimentStatus.PUBLISHED)
            .first()
        )
        if assignment is None:
            raise NotFound(message="과제를 찾을 수 없어요.")
        if assignment.status == AssignmentStatus.DONE:
            return assignment
        assignment.status = AssignmentStatus.DONE
        assignment.save(update_fields=["status", "updated_at"])
        return assignment


def _review_experiments_by_concept(concept_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    if not concept_ids:
        return {}
    links = (
        ExperimentConcept.objects.select_related("experiment")
        .filter(
            concept_id__in=concept_ids,
            experiment__status=ExperimentStatus.PUBLISHED,
        )
        .exclude(experiment__type_id=ExperimentTypeKey.CACHE_TOGGLE)
        .order_by("concept_id", "experiment__sort_order", "experiment__slug", "experiment_id")
    )
    grouped: dict[int, list[dict[str, Any]]] = {}
    seen: dict[int, set[int]] = {}
    for link in links:
        bucket = grouped.setdefault(link.concept_id, [])
        if len(bucket) >= REVIEW_EXPERIMENTS_LIMIT:
            continue
        exp_seen = seen.setdefault(link.concept_id, set())
        if link.experiment_id in exp_seen:
            continue
        exp_seen.add(link.experiment_id)
        bucket.append(
            {
                "slug": link.experiment.slug,
                "title": link.experiment.title,
                "type_key": link.experiment.type_id,
            }
        )
    return grouped


def _review_questions_by_concept(concept_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    if not concept_ids:
        return {}
    links = (
        QuestionConcept.objects.select_related("question")
        .filter(
            concept_id__in=concept_ids,
            question__verified=True,
            question__experiment__status=ExperimentStatus.PUBLISHED,
        )
        .annotate(
            _src_rank=Case(
                When(question__source=QuestionSource.CONTENT, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        )
        .order_by("concept_id", "_src_rank", "question_id")
    )
    grouped: dict[int, list[dict[str, Any]]] = {}
    seen: dict[int, set[int]] = {}
    for link in links:
        bucket = grouped.setdefault(link.concept_id, [])
        if len(bucket) >= REVIEW_QUESTIONS_LIMIT:
            continue
        q_seen = seen.setdefault(link.concept_id, set())
        if link.question_id in q_seen:
            continue
        q_seen.add(link.question_id)
        q = link.question
        bucket.append(
            {
                "id": q.id,
                "key": q.key,
                "kind": q.kind,
                "body": q.body,
                "choices": q.choices,
                "context": AttemptContext.REVIEW.value,
            }
        )
    return grouped


def get_today_reviews(*, user: User, now: datetime | None = None) -> dict[str, Any]:
    """Return due review schedules for the current KST service date (D36)."""
    current_time = utc_now() if now is None else now
    today = service_date(current_time)
    start_of_today = kst_midnight(today)
    start_of_tomorrow = kst_midnight(today + timedelta(days=1))

    qs = ReviewSchedule.objects.select_related("concept", "concept__building").filter(
        user=user,
        next_review_at__lt=start_of_tomorrow,
    )
    total = qs.count()
    due = list(qs.order_by("next_review_at", "id")[:TODAY_REVIEWS_LIMIT]) if total else []
    concept_ids = [schedule.concept_id for schedule in due]

    experiments_map = _review_experiments_by_concept(concept_ids)
    questions_map = _review_questions_by_concept(concept_ids)

    reviews: list[dict[str, Any]] = []
    for schedule in due:
        concept = schedule.concept
        building_slug = (
            concept.building.slug
            if concept.building_id is not None and concept.building is not None
            else None
        )
        reviews.append(
            {
                "concept_id": concept.id,
                "concept_slug": concept.slug,
                "concept_name": concept.name,
                "building_slug": building_slug,
                "next_review_at": schedule.next_review_at,
                "interval_days": schedule.interval_days,
                "streak": schedule.streak,
                "overdue": schedule.next_review_at < start_of_today,
                "experiments": experiments_map.get(concept.id, []),
                "questions": questions_map.get(concept.id, []),
            }
        )

    return {
        "service_date": today,
        "total": total,
        "reviews": reviews,
    }

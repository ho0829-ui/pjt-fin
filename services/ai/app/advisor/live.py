"""Live advisor: an LLM tool loop through ``app.llm.client`` (``LLM_MODE=live``).

- At most ``MAX_STEPS`` LLM calls. Each call has ``max_tokens = STEP_MAX_TOKENS`` and its own
  ``STEP_TIMEOUT_SEC``; a timeout or an LLM error is transient → ``LLMUnavailableError``
  (HTTP 503, the Worker retries).
- Every reply must be one JSON tool call. Anything else is recorded as ``invalid_reply``
  and costs a step. Reaching the limit without ``assign_task`` = ``exhausted`` (permanent:
  200 ``failed``, D45 M7).
- ``build_simulator_config`` merges the override onto the base config and validates it with
  the type schema; only a valid result is kept. ``assign_task`` uses the last valid config of
  that misconception, else the content's ``misconceptions[].config`` — itself validated
  again; if that fails too the run fails permanently (``invalid_config``).
- Tools read the DB with their own short sessions; no connection is held during LLM calls.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.advisor import prompts
from app.advisor import repository as repo
from app.advisor.configs import merge_config, validate_config
from app.advisor.repository import AttemptInfo, Misconception, QuestionContext
from app.advisor.rules import misconception_reason
from app.advisor.steps import INVALID_TOOL, StepLog
from app.llm.client import ChatMessage, LLMClient, LLMUnavailableError, estimate_tokens

MAX_STEPS = 5
STEP_MAX_TOKENS = 600
STEP_TIMEOUT_SEC = 15.0
TEMPERATURE = 0.2
REASON_MAX_CHARS = 300
PROMPT_OVERHEAD_TOKENS = 1_500
ASSISTANT_ECHO_MAX_CHARS = 2_000
INVALID_REPLY_HINT = 'JSON 객체 하나 {"tool": ..., "args": {...}}로 답하세요'

LiveStatus = Literal["assign", "exhausted", "invalid_config"]


@dataclass(slots=True)
class LiveContext:
    user_id: int
    attempt: AttemptInfo
    question: QuestionContext
    concept_ids: list[int]
    options: list[Misconception]  # misconceptions the LLM may choose (not yet assigned)


@dataclass(slots=True)
class LiveOutcome:
    status: LiveStatus
    misconception: Misconception | None = None
    reason: str | None = None
    config: dict[str, Any] | None = None
    config_source: Literal["llm", "content"] | None = None
    assign_tokens: int = 0
    assign_started: float | None = None


@dataclass(slots=True)
class _Loop:
    ctx: LiveContext
    steps: StepLog
    sessions: async_sessionmaker[AsyncSession]
    candidates: dict[str, dict[str, Any]] = field(default_factory=dict)


def budget_estimate(ctx: LiveContext) -> int:
    """Tokens reserved on ``ai:budget`` before the loop (settled to the real count after)."""
    task = estimate_tokens(prompts.dumps(task_data(ctx)))
    return MAX_STEPS * (task + PROMPT_OVERHEAD_TOKENS + STEP_MAX_TOKENS)


def task_data(ctx: LiveContext) -> dict[str, Any]:
    q = ctx.question
    return {
        "experiment": {"slug": q.experiment_slug, "title": q.experiment_title, "type": q.type_key},
        "base_config": q.base_config,
        "config_schema": q.config_schema,
        "selectable_misconceptions": [
            {"id": m.id, "text": m.text, "content_config": m.config} for m in ctx.options
        ],
        "wrong_question": {
            "key": q.key,
            "kind": q.kind,
            "body": q.body,
            "choices": q.choices,
            "learner_answer": ctx.attempt.answer,
            "correct_answer": q.answer,
            "linked_misconception_id": q.misconception_id,
            "hint_level": ctx.attempt.hint_level,
        },
    }


def parse_reply(text: str) -> tuple[str, dict[str, Any]] | None:
    """``{"tool": str, "args": {...}}`` (code fences and text around it tolerated)."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        value = json.loads(text[start : end + 1])
    except ValueError:
        return None
    if not isinstance(value, dict):
        return None
    tool, args = value.get("tool"), value.get("args", {})
    if not isinstance(tool, str) or not isinstance(args, dict):
        return None
    return tool, args


def _clean_reason(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    text = " ".join(raw.split())
    if not text:
        return None
    return text if len(text) <= REASON_MAX_CHARS else text[: REASON_MAX_CHARS - 1] + "…"


async def _call(client: LLMClient, messages: list[ChatMessage], timeout: float) -> Any:
    try:
        return await asyncio.wait_for(
            client.chat(messages, max_tokens=STEP_MAX_TOKENS, temperature=TEMPERATURE),
            timeout=timeout,
        )
    except TimeoutError:
        raise LLMUnavailableError("LLM 요청 시간이 초과되었어요.") from None


async def _read_tool(loop: _Loop, tool: str) -> tuple[Any, dict[str, Any]]:
    """Run a read tool → (result for the LLM, summary for ``agent_runs.steps``)."""
    ctx = loop.ctx
    async with loop.sessions() as session:
        if tool == "get_wrong_answers":
            rows = await repo.recent_wrong_answers(session, ctx.user_id, ctx.question.experiment_id)
            return rows, {"count": len(rows)}
        if tool == "get_learning_history":
            history = await repo.learning_history(session, ctx.user_id, ctx.question.experiment_id)
            return history, {"attempts": history["attempts"]}
        pre = await repo.prerequisites(session, ctx.concept_ids)
        return pre, {"concepts": len(pre)}


def _build(loop: _Loop, args: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    mid = args.get("misconception_id")
    override = args.get("config")
    chosen = next((m for m in loop.ctx.options if m.id == mid), None)
    if chosen is None:
        return {"ok": False, "errors": ["선택 가능한 오개념 id가 아닙니다"]}, {
            "valid": False,
            "errors": 1,
        }
    if not isinstance(override, dict):
        return {"ok": False, "errors": ["config는 JSON 객체여야 합니다"]}, {
            "misconception_id": chosen.id,
            "valid": False,
            "errors": 1,
        }
    merged = merge_config(loop.ctx.question.base_config, override)
    errors = validate_config(loop.ctx.question.config_schema, merged)
    if not errors:
        loop.candidates[chosen.id] = merged
    summary = {
        "misconception_id": chosen.id,
        "source": "llm",
        "keys": sorted(str(k) for k in override)[:10],
        "valid": not errors,
        "errors": len(errors),
    }
    return {"ok": not errors, "errors": errors}, summary


def _assign(
    loop: _Loop, args: dict[str, Any], tokens: int, started: float
) -> LiveOutcome | dict[str, Any]:
    """Final decision, or an error result for the LLM (unknown misconception id)."""
    ctx = loop.ctx
    chosen = next((m for m in ctx.options if m.id == args.get("misconception_id")), None)
    if chosen is None:
        return {"ok": False, "errors": ["선택 가능한 오개념 id가 아닙니다"]}
    reason = _clean_reason(args.get("reason")) or misconception_reason(
        ctx.question.key, ctx.attempt.answer, chosen
    )
    config = loop.candidates.get(chosen.id)
    if config is not None:
        return LiveOutcome(
            "assign", chosen, reason, config, "llm", assign_tokens=tokens, assign_started=started
        )
    # No valid LLM config for it: the content's reproduction config, validated again.
    fallback_started = time.perf_counter()
    errors = validate_config(ctx.question.config_schema, chosen.config)
    loop.steps.add(
        "build_simulator_config",
        {"misconception_id": chosen.id, "source": "content"},
        {"valid": not errors, "errors": len(errors)},
        started=fallback_started,
    )
    if errors:
        return LiveOutcome("invalid_config", chosen, assign_tokens=tokens, assign_started=started)
    return LiveOutcome(
        "assign",
        chosen,
        reason,
        chosen.config,
        "content",
        assign_tokens=tokens,
        assign_started=started,
    )


async def run_loop(
    client: LLMClient,
    ctx: LiveContext,
    steps: StepLog,
    sessions: async_sessionmaker[AsyncSession],
    *,
    step_timeout: float | None = None,
    nonce_factory: Callable[[], str] = prompts.new_nonce,
) -> LiveOutcome:
    timeout = STEP_TIMEOUT_SEC if step_timeout is None else step_timeout
    loop = _Loop(ctx=ctx, steps=steps, sessions=sessions)
    nonce = nonce_factory()
    messages: list[ChatMessage] = [
        {"role": "system", "content": prompts.build_system(nonce=nonce, max_steps=MAX_STEPS)},
        {"role": "user", "content": prompts.build_task(nonce=nonce, data=task_data(ctx))},
    ]
    for index in range(MAX_STEPS):
        started = time.perf_counter()
        reply = await _call(client, messages, timeout)
        tokens = int(reply.tokens_in) + int(reply.tokens_out)
        remaining = MAX_STEPS - index - 1
        call = parse_reply(reply.text)
        result: Any
        if call is None:
            steps.add(INVALID_TOOL, {}, {"chars": len(reply.text)}, tokens=tokens, started=started)
            tool, result = "error", {"error": INVALID_REPLY_HINT}
        else:
            tool, args = call
            if tool == "assign_task":
                decided = _assign(loop, args, tokens, started)
                if isinstance(decided, LiveOutcome):
                    return decided
                steps.add("assign_task", {}, {"accepted": False}, tokens=tokens, started=started)
                result = decided
            elif tool == "build_simulator_config":
                result, summary = _build(loop, args)
                steps.add(tool, {}, summary, tokens=tokens, started=started)
            elif tool in ("get_wrong_answers", "get_learning_history", "get_prerequisites"):
                result, summary = await _read_tool(loop, tool)
                steps.add(tool, {}, summary, tokens=tokens, started=started)
            else:
                steps.add(INVALID_TOOL, {}, {"unknown_tool": True}, tokens=tokens, started=started)
                tool, result = "error", {"error": "없는 도구입니다"}
        messages.append({"role": "assistant", "content": reply.text[:ASSISTANT_ECHO_MAX_CHARS]})
        messages.append(
            {
                "role": "user",
                "content": prompts.tool_result(
                    nonce=nonce, tool=tool, result=result, remaining=remaining
                ),
            }
        )
    return LiveOutcome("exhausted")

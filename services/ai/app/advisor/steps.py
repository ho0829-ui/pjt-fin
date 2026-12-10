"""``agent_runs.steps`` records. Mock and live write the same shape:

    {"step": 1, "tool": "schedule_review", "input": {...}, "output": {...},
     "tokens": 0, "ms": 3}

``input``/``output`` are summaries — ids, keys, counts, flags. Never question bodies,
answers, generated text or anything personal (06-ai.md §1 안전장치, 03-database.md §6).
``tokens`` is the LLM tokens (in + out) of the call that chose the tool (0 in mock and for
the server's own deterministic steps).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

TOOLS = (
    "get_learning_history",
    "get_wrong_answers",
    "get_prerequisites",
    "search_experiments",
    "build_simulator_config",
    "assign_task",
    "schedule_review",
)
# A live reply that was not a valid tool call is recorded under this name.
INVALID_TOOL = "invalid_reply"


@dataclass(slots=True)
class StepLog:
    steps: list[dict[str, Any]] = field(default_factory=list)
    tokens: int = 0

    def add(
        self,
        tool: str,
        input: dict[str, Any],
        output: dict[str, Any],
        *,
        tokens: int = 0,
        started: float | None = None,
    ) -> None:
        ms = 0 if started is None else max(0, round((time.perf_counter() - started) * 1000))
        self.tokens += tokens
        self.steps.append(
            {
                "step": len(self.steps) + 1,
                "tool": tool,
                "input": input,
                "output": output,
                "tokens": tokens,
                "ms": ms,
            }
        )

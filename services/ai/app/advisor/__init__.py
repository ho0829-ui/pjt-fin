"""지도교수 (F-ADV): ``POST /ai/v1/internal/advisor/run`` behind the Worker.

- ``service``: one run — checks, review schedule update, assignment (06-ai.md §2, D44)
- ``spaced``: simplified SM-2 for ``review_schedules``
- ``configs``: merge + JSON Schema check of simulator configs (``experiment_types``)
- ``rules``: mock mode (rule based, no LLM call, 0 tokens)
- ``live``: LLM tool loop (max 5 steps) through ``app.llm.client``
- ``steps``: ``agent_runs.steps`` records (same shape in mock and live)
"""

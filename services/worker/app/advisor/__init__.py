"""F-ADV Worker side: the `events:attempt` consumer (group `advisor`) and the KST 06:00 daily
job (expire overdue tasks, `trigger=schedule`). The advisor itself runs in the AI Service
(`/ai/v1/internal/advisor/run`); the Worker only routes messages and keeps the schedule."""

# syntax=docker/dockerfile:1

FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

COPY pyproject.toml uv.lock ./
COPY packages/common/pyproject.toml packages/common/pyproject.toml
COPY services/core/pyproject.toml services/core/pyproject.toml
COPY services/ai/pyproject.toml services/ai/pyproject.toml
COPY services/realtime/pyproject.toml services/realtime/pyproject.toml
COPY services/worker/pyproject.toml services/worker/pyproject.toml

RUN uv sync --frozen --no-dev --no-install-workspace --package campus-worker

COPY packages/common packages/common

RUN uv sync --frozen --no-dev --no-editable --package campus-worker

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home app

WORKDIR /app/services/worker

COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app services/worker/app /app/services/worker/app
# Content sync source (read-only, root-owned): found by walking up from /app/services/worker
COPY content /app/content
COPY docs/openapi/schemas/experiment-types /app/docs/openapi/schemas/experiment-types

USER app

EXPOSE 8003

CMD ["python", "-m", "app"]

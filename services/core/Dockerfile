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

RUN uv sync --frozen --no-dev --no-install-workspace --package campus-core

COPY packages/common packages/common

RUN uv sync --frozen --no-dev --no-editable --package campus-core

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home app

WORKDIR /app/services/core

COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app services/core/app /app/services/core/app
# Alembic migrations for the one-off deploy task (F-INFRA):
#   alembic -c /app/packages/common/alembic.ini upgrade head
COPY --chown=app:app packages/common/alembic.ini /app/packages/common/alembic.ini
COPY --chown=app:app packages/common/migrations /app/packages/common/migrations

USER app

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

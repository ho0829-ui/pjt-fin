import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.routers import admin, internal, internal_advisor, ta, usage
from campus_common import create_app, get_settings
from campus_common.config import Settings

API_PREFIX = "/ai/v1"

logger = logging.getLogger(__name__)


def check_ai_budget_setting(settings: Settings) -> None:
    """Live answers need a global daily budget (D16, 06-ai.md §4). The value is not logged.

    - prod + live + empty ``AI_DAILY_BUDGET_TOKENS`` → refuse to start
    - local + live + empty → one warning (unlimited)
    - mock, or test → nothing (unlimited)
    """
    if settings.llm_mode != "live" or settings.ai_daily_budget_tokens is not None:
        return
    if settings.env == "prod":
        raise RuntimeError(
            "AI_DAILY_BUDGET_TOKENS must be set when ENV=prod and LLM_MODE=live "
            "(global daily AI budget, docs/spec/06-ai.md §4)"
        )
    if settings.env == "local":
        logger.warning(
            "AI_DAILY_BUDGET_TOKENS is empty with LLM_MODE=live: the global daily AI budget "
            "is unlimited"
        )


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    check_ai_budget_setting(get_settings())
    yield


app = create_app(
    "ai",
    health_path=f"{API_PREFIX}/health",
    health_extra=lambda: {"llm_mode": get_settings().llm_mode},
    lifespan=lifespan,
    title="CS Campus AI Service",
)

app.include_router(ta.router, prefix=API_PREFIX)
app.include_router(usage.router, prefix=API_PREFIX)
app.include_router(admin.router, prefix=API_PREFIX)
app.include_router(internal.router, prefix=API_PREFIX)
app.include_router(internal_advisor.router, prefix=API_PREFIX)

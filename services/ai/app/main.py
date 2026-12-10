from app.routers import admin, internal
from campus_common import create_app, get_settings

API_PREFIX = "/ai/v1"

app = create_app(
    "ai",
    health_path=f"{API_PREFIX}/health",
    health_extra=lambda: {"llm_mode": get_settings().llm_mode},
    title="CS Campus AI Service",
)

app.include_router(admin.router, prefix=API_PREFIX)
app.include_router(internal.router, prefix=API_PREFIX)

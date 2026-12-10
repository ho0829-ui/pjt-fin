"""Core API FastAPI application (🔒 F-BASE).

All 13 domain routers from docs/ownership.md are pre-registered under /api/v1
so domain PRs only edit their own router/service/repository/schema files.
"""

from fastapi import APIRouter

from app.response_cache import install_response_cache
from app.routers import (
    advisor,
    auth,
    campus,
    conference,
    content_admin,
    control_room,
    experiments,
    golden_bell,
    library,
    lounge,
    me,
    my_lab,
    questions,
)
from campus_common import create_app

API_PREFIX = "/api/v1"

DOMAIN_ROUTERS: dict[str, APIRouter] = {
    "auth": auth.router,
    "me": me.router,
    "my_lab": my_lab.router,
    "campus": campus.router,
    "experiments": experiments.router,
    "questions": questions.router,
    "advisor": advisor.router,
    "library": library.router,
    "lounge": lounge.router,
    "conference": conference.router,
    "golden_bell": golden_bell.router,
    "control_room": control_room.router,
    "content_admin": content_admin.router,
}

app = create_app(
    "core",
    health_path=f"{API_PREFIX}/health",
    title="CS Campus Core API",
)

for _domain_router in DOMAIN_ROUTERS.values():
    app.include_router(_domain_router, prefix=API_PREFIX)

# Public GET response cache + control-room cache switch (F-CTRL, D45 M10)
install_response_cache(app)

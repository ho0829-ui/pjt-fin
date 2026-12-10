from fastapi import FastAPI

from campus_common import get_settings

app = FastAPI(title="CS Campus AI Service", version="0.1.0")


@app.get("/ai/v1/health")
async def health() -> dict[str, dict[str, str]]:
    settings = get_settings()
    return {
        "data": {
            "status": "ok",
            "service": "ai",
            "llm_mode": settings.llm_mode,
        }
    }

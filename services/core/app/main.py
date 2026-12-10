from fastapi import FastAPI

app = FastAPI(title="CS Campus Core API", version="0.1.0")


@app.get("/api/v1/health")
async def health() -> dict[str, dict[str, str]]:
    return {
        "data": {
            "status": "ok",
            "service": "core",
        }
    }

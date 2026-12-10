from fastapi import FastAPI

app = FastAPI(title="CS Campus Realtime Service", version="0.1.0")


@app.get("/rt/v1/health")
async def health() -> dict[str, dict[str, str]]:
    return {
        "data": {
            "status": "ok",
            "service": "realtime",
        }
    }

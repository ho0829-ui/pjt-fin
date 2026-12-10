from campus_common import create_app

app = create_app(
    "realtime",
    health_path="/rt/v1/health",
    title="CS Campus Realtime Service",
)

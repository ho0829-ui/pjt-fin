from campus_common import create_app, get_settings

app = create_app(
    "ai",
    health_path="/ai/v1/health",
    health_extra=lambda: {"llm_mode": get_settings().llm_mode},
    title="CS Campus AI Service",
)

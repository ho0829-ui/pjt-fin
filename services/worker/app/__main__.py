import argparse
import json

from campus_common import get_settings, service_date


def build_startup_payload() -> dict[str, str | int]:
    """Build non-sensitive startup metadata for worker diagnostics."""
    settings = get_settings()
    return {
        "service": "worker",
        "status": "ready",
        "env": settings.env,
        "service_date": service_date().isoformat(),
        "metrics_port": settings.worker_metrics_port,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CS Campus background worker")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Print readiness payload and exit immediately",
    )
    parser.parse_args(argv)

    payload = build_startup_payload()
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

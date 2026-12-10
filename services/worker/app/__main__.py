import argparse
import asyncio
import json
import logging
import sys

from campus_common import get_settings, service_date
from campus_common.redis import STREAM_EVENTS_CONTENT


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
    parser.add_argument(
        "--stream",
        default=STREAM_EVENTS_CONTENT,
        help=argparse.SUPPRESS,  # tests and debugging only (isolated stream key)
    )
    args = parser.parse_args(argv)

    payload = build_startup_payload()
    print(json.dumps(payload, ensure_ascii=False), flush=True)
    if args.check:
        return 0

    from app.runner import serve

    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    asyncio.run(serve(stream=args.stream))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""`python -m app`: the long-running Worker (ECS task).

stdout is line-delimited JSON only: first the startup payload (one line, flushed), then
the JSON log records (`campus_common.logging`, 09-conventions). The human-facing CLI
`python -m app.content …` keeps plain-text logs on stderr so its report on stdout stays
clean.
"""

import argparse
import asyncio
import json

from campus_common import get_settings, service_date
from campus_common.logging import configure_logging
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
        # Tests and debugging only (isolated stream key). An overridden stream also turns off
        # the golden bell grader, which reads the shared `gb:active` set.
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args(argv)

    payload = build_startup_payload()
    print(json.dumps(payload, ensure_ascii=False), flush=True)
    if args.check:
        return 0

    from app.runner import serve

    configure_logging("worker")
    asyncio.run(serve(stream=args.stream, golden_bell=args.stream == STREAM_EVENTS_CONTENT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

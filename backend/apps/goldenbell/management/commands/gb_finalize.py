from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from apps.common.exceptions import ApiError
from apps.goldenbell.services import finalize_event, reset_finalize_failures


class Command(BaseCommand):
    help = "Finalize an ended Golden Bell event idempotently from Redis into PostgreSQL (D51)."

    def add_arguments(self, parser) -> None:
        parser.add_argument("event_id", type=int, help="GbEvent primary key to finalize.")
        parser.add_argument(
            "--repair",
            action="store_true",
            help="Force-end a stuck live event (END Lua + DB ended) before finalizing (L1).",
        )

    def handle(self, *args, **options) -> None:
        event_id = int(options["event_id"])
        repair = bool(options["repair"])
        reset_finalize_failures(event_id)
        try:
            result = finalize_event(event_id, repair=repair)
        except ApiError as exc:
            reason = exc.details.get("reason", exc.code)
            if reason == "not_started":
                raise CommandError(
                    f"Golden Bell event {event_id} has not started yet ({reason}). "
                    "Scheduled events cannot be finalized or repaired."
                ) from exc
            raise CommandError(
                f"Golden Bell event {event_id} cannot be finalized ({reason}). "
                "Use --repair for a live event."
            ) from exc
        if not result.found:
            raise CommandError(f"Golden Bell event {event_id} does not exist.")
        self.stdout.write(
            f"event={event_id} recomputed={result.recomputed} "
            f"participants={result.participants} answers={result.answers_saved}"
        )

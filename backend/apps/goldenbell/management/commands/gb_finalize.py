from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from apps.goldenbell.services import finalize_event


class Command(BaseCommand):
    help = "Finalize a Golden Bell event idempotently from Redis into PostgreSQL (D51)."

    def add_arguments(self, parser) -> None:
        parser.add_argument("event_id", type=int, help="GbEvent primary key to finalize.")

    def handle(self, *args, **options) -> None:
        event_id = int(options["event_id"])
        result = finalize_event(event_id)
        if not result.found:
            raise CommandError(f"Golden Bell event {event_id} does not exist.")
        self.stdout.write(
            f"event={event_id} recomputed={result.recomputed} "
            f"participants={result.participants} answers={result.answers_saved}"
        )

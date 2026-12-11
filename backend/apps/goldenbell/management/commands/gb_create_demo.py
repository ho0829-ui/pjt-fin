from __future__ import annotations

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.goldenbell.services import create_demo_event


class Command(BaseCommand):
    help = "Create a scheduled demo Golden Bell event from demo_questions.json (D59)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--questions",
            type=int,
            default=5,
            help="Number of demo questions to snapshot (1..30, default 5).",
        )
        parser.add_argument(
            "--time-limit-sec",
            type=int,
            default=15,
            help="Per-question time limit in seconds (5..60, default 15).",
        )
        parser.add_argument(
            "--title",
            type=str,
            default="CS 캠퍼스 데모 골든벨",
            help="Event title (max 100 chars).",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Allow creating a demo event even when DEBUG=False.",
        )

    def handle(self, *args, **options) -> None:
        if not settings.DEBUG and not options["force"]:
            raise CommandError("gb_create_demo requires DEBUG=1 or --force.")
        try:
            event = create_demo_event(
                questions_count=options["questions"],
                time_limit_sec=options["time_limit_sec"],
                title=options["title"],
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(str(event.id))

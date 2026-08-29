"""Put the starter content into a database that has none, and never twice."""

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.vocabulary.models import Word

FIXTURE = "seed.json"


class Command(BaseCommand):
    help = "Load the starter word packs, grammar and achievements, but only into an empty database."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Load the fixture even if content is already there, overwriting rows it names.",
        )

    def handle(self, *args, **options):
        """Safe to run on every single deploy — that is the whole point.

        A deploy step cannot ask whether this is the first one, so instead of
        guessing it looks: content already in the database means a previous
        deploy seeded it and learners have been using it since, so re-loading
        the fixture would quietly stamp on live rows. Only the starter content
        is in the fixture; accounts, progress and streaks are never in it and
        so are never at risk either way.
        """
        existing = Word.objects.count()
        if existing and not options["force"]:
            self.stdout.write(
                self.style.SUCCESS(f"{existing} words already here — leaving the database alone.")
            )
            return

        with transaction.atomic():
            call_command("loaddata", FIXTURE, verbosity=options["verbosity"])
        self.stdout.write(
            self.style.SUCCESS(f"Seeded starter content — {Word.objects.count()} words.")
        )

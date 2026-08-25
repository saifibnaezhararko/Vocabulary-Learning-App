"""Repair the Bengali (and fill pronunciation/antonyms) on imported words.

The wordlist PDF's Bengali column is unrecoverably mangled by a broken subset
font, so the correct text lives in ``apps.vocabulary.data.word_data``. Run this
after any ``import_wordlist`` to push the curated values into the database::

    python manage.py fix_word_data
"""

from django.core.management.base import BaseCommand

from apps.vocabulary.data.word_data import WORD_DATA
from apps.vocabulary.models import Word


class Command(BaseCommand):
    help = "Overwrite Bengali meanings, pronunciation and antonyms with curated data"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would change without writing",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        updated = 0
        unmatched = []

        for word in Word.objects.all().iterator():
            entry = WORD_DATA.get(word.english.strip().lower())
            if entry is None:
                unmatched.append(word.english)
                continue

            bengali, pronunciation, antonyms = entry
            changed = []
            if word.bengali_meaning != bengali:
                word.bengali_meaning = bengali
                changed.append("bengali_meaning")
            if word.pronunciation != pronunciation:
                word.pronunciation = pronunciation
                changed.append("pronunciation")
            if word.antonyms != antonyms:
                word.antonyms = antonyms
                changed.append("antonyms")

            if not changed:
                continue
            updated += 1
            if not dry_run:
                word.save(update_fields=changed)

        verb = "Would update" if dry_run else "Updated"
        self.stdout.write(self.style.SUCCESS(f"{verb} {updated} word(s)."))
        if unmatched:
            self.stdout.write(
                self.style.WARNING(
                    f"{len(unmatched)} word(s) have no curated entry: "
                    + ", ".join(sorted(unmatched)[:15])
                    + ("…" if len(unmatched) > 15 else "")
                )
            )

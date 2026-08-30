"""Pre-fetch Picture Vocab photos so the drill loads instantly.

Each uncached word costs one or more Pexels calls, too slow to do a roundful
of during a page load. Run this instead, in batches::

    python manage.py warm_picture_cache --limit 50
    python manage.py warm_picture_cache --limit 50 --ai

``--ai`` has Gemini write the search phrase first, which resolves the word
senses plain keyword search gets wrong ("becoming" the adjective, not plumbing
fittings). It is off by default because the Gemini free tier allows only 20
requests a day — worth enabling only on a paid key.

Every run also downloads the actual image file for any word whose photo was
only recorded as a URL, so the drill is served entirely from local media, and
fills in the caption shown under the photo for any row cached before captions
were kept.

Idempotent: words already cached are skipped, so re-running only picks up
what's left.
"""

from django.core.management.base import BaseCommand

from apps.vocabulary.models import Word, WordImage
from apps.vocabulary.services import pictures


class Command(BaseCommand):
    help = "Fetch and cache Picture Vocab photos for the GRE/IELTS words"

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=50,
            help="How many uncached words to fetch this run (default 50)",
        )
        parser.add_argument(
            "--ai",
            action="store_true",
            help="Have Gemini write the search phrase (needs quota; far better matches)",
        )

    def handle(self, *args, **options):
        if not pictures.is_available():
            self.stderr.write("PEXELS_API_KEY is not set — nothing to fetch.")
            return

        self._download_missing_files()
        self._backfill_captions(options["limit"])

        cached_ids = WordImage.objects.values_list("word_id", flat=True)
        pending = list(
            Word.objects.filter(
                is_public=True, pack__category__in=pictures.HARD_CATEGORIES
            )
            .exclude(id__in=cached_ids)
            .order_by("id")[: options["limit"]]
        )

        if not pending:
            self.stdout.write(self.style.SUCCESS("Every hard word already has a photo."))
            return

        found = 0
        for word in pending:
            photo = pictures.image_for(word, use_ai=options["ai"])
            if photo:
                found += 1
                self.stdout.write(f"  {word.english} -> {photo['pexels_url']}")
            else:
                self.stdout.write(f"  {word.english} -> no photo found")

        remaining = (
            Word.objects.filter(is_public=True, pack__category__in=pictures.HARD_CATEGORIES)
            .exclude(id__in=WordImage.objects.values_list("word_id", flat=True))
            .count()
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Cached {found}/{len(pending)} with a photo. {remaining} word(s) still uncached."
            )
        )

    def _backfill_captions(self, limit):
        """Fetch the caption for rows cached before the hint line existed."""
        stale = (
            WordImage.objects.filter(caption="")
            .exclude(pexels_url="")
            .select_related("word")[:limit]
        )
        filled = 0
        for image in stale:
            if pictures.store_caption(image):
                filled += 1
        if filled:
            self.stdout.write(self.style.SUCCESS(f"Filled in {filled} photo caption(s)."))

    def _download_missing_files(self):
        """Store the photo file for rows that only ever kept the Pexels URL."""
        stale = WordImage.objects.filter(image="").exclude(photo_url="").select_related("word")
        saved = 0
        for image in stale:
            if pictures.store_file(image):
                saved += 1
        if saved:
            self.stdout.write(self.style.SUCCESS(f"Downloaded {saved} photo file(s) to media."))

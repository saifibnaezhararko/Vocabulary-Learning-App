"""Build the GRE and IELTS word packs from the bundled exam word bank.

    python manage.py import_exam_words          # add/update, keep existing
    python manage.py import_exam_words --reset  # drop exam packs first

Idempotent: re-running updates existing words in place rather than
duplicating them.
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils.text import slugify

from apps.vocabulary.data.bengali_gre import BENGALI
from apps.vocabulary.data.ielts_words import IELTS_WORDS
from apps.vocabulary.models import PackCategory, PartOfSpeech, Word, WordPack

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
WORDS_PER_PACK = 25

POS_MAP = {
    "noun": PartOfSpeech.NOUN,
    "verb": PartOfSpeech.VERB,
    "adjective": PartOfSpeech.ADJ,
    "adverb": PartOfSpeech.ADV,
    "preposition": PartOfSpeech.PREP,
    "conjunction": PartOfSpeech.OTHER,
}

# Presentation order of the three Magoosh difficulty tiers.
GRE_TIERS = [
    ("basic", "Foundation", "Everyday academic words that show up across the whole test."),
    ("common", "High-Frequency", "The words that appear most often on real GRE questions."),
    ("advanced", "Advanced", "The hardest tier — where top scorers separate themselves."),
]


class Command(BaseCommand):
    help = "Import the 1000-word GRE bank and the IELTS academic word list into packs."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete existing GRE/IELTS packs before importing.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options["reset"]:
            deleted, _ = WordPack.objects.filter(
                category__in=[PackCategory.GRE, PackCategory.IELTS]
            ).delete()
            self.stdout.write(self.style.WARNING(f"Removed {deleted} existing exam rows."))

        gre_packs, gre_words = self._import_gre()
        ielts_packs, ielts_words = self._import_ielts()

        self.stdout.write(
            self.style.SUCCESS(
                f"GRE: {gre_words} words in {gre_packs} packs · "
                f"IELTS: {ielts_words} words in {ielts_packs} packs"
            )
        )

    # ---------- GRE ----------

    def _import_gre(self) -> tuple[int, int]:
        raw = json.loads((DATA_DIR / "gre_words.json").read_text(encoding="utf8"))
        by_tier: dict[str, list[dict]] = {}
        for entry in raw:
            by_tier.setdefault(entry["tier"], []).append(entry)

        pack_count = word_count = 0
        order = 1

        for tier, label, blurb in GRE_TIERS:
            entries = sorted(by_tier.get(tier, []), key=lambda e: e["word"].lower())
            for chunk_index, chunk in enumerate(_chunks(entries, WORDS_PER_PACK), start=1):
                pack = self._upsert_pack(
                    category=PackCategory.GRE,
                    order=order,
                    title=f"GRE {label} {chunk_index}",
                    description=blurb,
                )
                pack_count += 1
                for position, entry in enumerate(chunk, start=1):
                    bengali, synonyms, antonyms = BENGALI.get(
                        entry["word"].lower(), ("", [], [])
                    )
                    self._upsert_word(
                        pack=pack,
                        english=entry["word"],
                        english_meaning=entry["definition"],
                        bengali_meaning=bengali,
                        part_of_speech=POS_MAP.get(entry["pos"], PartOfSpeech.OTHER),
                        synonyms=synonyms,
                        antonyms=antonyms,
                        examples=[entry["example"]] if entry["example"] else [],
                        position=position,
                    )
                    word_count += 1
                order += 1

        return pack_count, word_count

    # ---------- IELTS ----------

    def _import_ielts(self) -> tuple[int, int]:
        # A headword must live in exactly one pack. Two rows for the same word
        # would give the learner two independent SRS records — they'd review it
        # twice and the mastery totals would double-count it. The GRE bank is
        # imported first, so anything already there wins.
        seen = {
            word.lower()
            for word in Word.objects.filter(pack__category=PackCategory.GRE).values_list(
                "english", flat=True
            )
        }
        entries = []
        skipped = 0
        for row in IELTS_WORDS:
            key = row[0].lower()
            if key in seen:
                skipped += 1
                continue
            seen.add(key)
            entries.append(row)

        if skipped:
            self.stdout.write(
                self.style.WARNING(
                    f"Skipped {skipped} IELTS headword(s) already covered by the GRE bank."
                )
            )

        pack_count = word_count = 0
        for order, chunk in enumerate(_chunks(entries, WORDS_PER_PACK), start=1):
            pack = self._upsert_pack(
                category=PackCategory.IELTS,
                order=order,
                title=f"IELTS Academic {order}",
                description=(
                    "Academic Word List headwords — roughly 10% of every academic "
                    "text you will meet in IELTS Reading and Listening."
                ),
            )
            pack_count += 1
            for position, row in enumerate(chunk, start=1):
                word, pos, meaning, bengali, synonyms, antonyms, example = row
                self._upsert_word(
                    pack=pack,
                    english=word,
                    english_meaning=meaning,
                    bengali_meaning=bengali,
                    part_of_speech=POS_MAP.get(pos, PartOfSpeech.OTHER),
                    synonyms=[s for s in synonyms if s],
                    antonyms=[a for a in antonyms if a],
                    examples=[example] if example else [],
                    position=position,
                )
                word_count += 1

        return pack_count, word_count

    # ---------- helpers ----------

    def _upsert_pack(self, *, category, order, title, description) -> WordPack:
        pack, _ = WordPack.objects.update_or_create(
            category=category,
            order=order,
            defaults={
                "title": title,
                "slug": slugify(f"{category}-pack-{order}"),
                "description": description,
                "unlock_threshold": 60,
                "is_active": True,
            },
        )
        return pack

    def _upsert_word(
        self,
        *,
        pack,
        english,
        english_meaning,
        bengali_meaning,
        part_of_speech,
        synonyms,
        antonyms,
        examples,
        position,
    ) -> None:
        Word.objects.update_or_create(
            pack=pack,
            english=english,
            defaults={
                "english_meaning": english_meaning,
                "bengali_meaning": bengali_meaning,
                "part_of_speech": part_of_speech,
                "synonyms": synonyms,
                "antonyms": antonyms,
                "example_sentences": examples,
                "order_in_pack": position,
            },
        )


def _chunks(items: list, size: int):
    for start in range(0, len(items), size):
        yield items[start : start + size]

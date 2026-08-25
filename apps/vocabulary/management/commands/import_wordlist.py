"""Import vocabulary from VocabPractice FREE Wordlist PDF (parsed JSON)."""
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import models

from apps.vocabulary.data.word_data import WORD_DATA
from apps.vocabulary.models import PackCategory, PartOfSpeech, Word, WordPack

# Advanced section starts on PDF page 15 (see extract)
ADVANCED_START_PAGE = 15
PACK_SIZE = 20


def guess_pos(english: str, meaning: str) -> str:
    meaning_l = (meaning or "").lower()
    if meaning_l.startswith(("a ", "an ", "the ", "someone who", "a person")):
        return PartOfSpeech.NOUN
    if meaning_l.startswith(("to ", "give ", "make ", "become ", "having ", "inclined ")):
        if meaning_l.startswith("having ") or meaning_l.startswith("inclined "):
            return PartOfSpeech.ADJ
        return PartOfSpeech.VERB
    if meaning_l.startswith(
        (
            "characterized",
            "existing",
            "relating",
            "able ",
            "declared",
            "formed",
            "difficult",
            "more than",
            "of,",
            "marked by",
            "lasting",
            "said or",
            "plausible",
            "stubbornly",
        )
    ):
        return PartOfSpeech.ADJ
    return PartOfSpeech.OTHER


class Command(BaseCommand):
    help = "Import all words from VocabPractice FREE Wordlist (parsed_words_unique.json)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--json",
            default="parsed_words_unique.json",
            help="Path to parsed JSON from extract_wordlist_pdf.py",
        )
        parser.add_argument(
            "--replace",
            action="store_true",
            help="Delete existing free-wordlist packs before import",
        )

    def handle(self, *args, **options):
        import json

        path = Path(options["json"])
        if not path.is_file():
            path = Path.cwd() / options["json"]
        if not path.is_file():
            self.stderr.write(self.style.ERROR(f"JSON not found: {options['json']}"))
            self.stderr.write("Run: python scripts/extract_wordlist_pdf.py")
            return

        words = json.loads(path.read_text(encoding="utf-8"))
        self.stdout.write(f"Loaded {len(words)} words from {path}")

        if options["replace"]:
            # Remove previous free wordlist packs and old sample seed packs
            deleted, _ = WordPack.objects.filter(
                models.Q(slug__startswith="free-")
                | models.Q(slug__in=["basic-pack-1", "basic-pack-2"])
            ).delete()
            self.stdout.write(f"Removed previous packs (cascade rows: {deleted})")

        basic = [w for w in words if w.get("page", 0) < ADVANCED_START_PAGE]
        advanced = [w for w in words if w.get("page", 0) >= ADVANCED_START_PAGE]

        basic_packs = self._create_packs(
            basic,
            category=PackCategory.BASIC,
            prefix="free-basic",
            title_prefix="Basic Free Pack",
        )
        hard_packs = self._create_packs(
            advanced,
            category=PackCategory.HARD,
            prefix="free-advanced",
            title_prefix="Advanced Free Pack",
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {len(basic)} basic words into {basic_packs} packs, "
                f"{len(advanced)} advanced words into {hard_packs} packs."
            )
        )

    def _create_packs(self, word_list, category, prefix, title_prefix) -> int:
        if not word_list:
            return 0

        pack_count = 0
        for i in range(0, len(word_list), PACK_SIZE):
            chunk = word_list[i : i + PACK_SIZE]
            pack_num = (i // PACK_SIZE) + 1
            pack_count += 1
            slug = f"{prefix}-pack-{pack_num}"
            pack, created = WordPack.objects.update_or_create(
                slug=slug,
                defaults={
                    "title": f"{title_prefix} {pack_num}",
                    "category": category,
                    "order": pack_num,
                    "description": (
                        f"From VocabPractice FREE Wordlist — "
                        f"{len(chunk)} words (pack {pack_num})."
                    ),
                    "unlock_threshold": 60,
                    "is_active": True,
                },
            )
            # Clear existing words in this pack for clean re-import
            pack.words.all().delete()
            for order, item in enumerate(chunk, start=1):
                english = item["english"].strip()
                sentences = item.get("example_sentences") or []
                # Ensure at least one example; pad with meaning-based sentence if needed
                if len(sentences) < 2 and item.get("english_meaning"):
                    sentences = list(sentences)
                    sentences.append(f"The word '{english}' means: {item['english_meaning']}")
                    sentences = sentences[:2]

                # The PDF's Bengali column is mangled by a broken subset font,
                # so curated data always wins where we have it.
                curated = WORD_DATA.get(english.lower())
                if curated:
                    bengali, pronunciation, antonyms = curated
                else:
                    bengali = item.get("bengali_meaning") or item.get("english_meaning", "")
                    pronunciation, antonyms = "", []

                Word.objects.create(
                    pack=pack,
                    english=english,
                    pronunciation=pronunciation,
                    english_meaning=item.get("english_meaning", ""),
                    bengali_meaning=bengali,
                    part_of_speech=guess_pos(english, item.get("english_meaning", "")),
                    synonyms=item.get("synonyms") or [],
                    antonyms=antonyms,
                    example_sentences=sentences,
                    order_in_pack=order,
                )
            action = "Created" if created else "Updated"
            self.stdout.write(f"  {action} {pack.title} ({len(chunk)} words)")

        return pack_count

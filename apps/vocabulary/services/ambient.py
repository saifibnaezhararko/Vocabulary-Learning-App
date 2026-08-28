"""Ambient vocabulary replacement.

Take any English text the learner is already reading and swap a small
percentage of its ordinary words for the GRE/IELTS word that means the same
thing. The learner has to recover the meaning from the surrounding sentence,
which is how vocabulary is actually acquired outside a classroom.

This needs no LLM: every word in the bank already carries a synonym list, so
inverting that list gives a direct ``common word -> exam word`` index.
"""

from __future__ import annotations

import random
import re
from functools import lru_cache

from apps.vocabulary.models import MeaningLanguage, Word

# Never swap these, even if they appear as somebody's synonym — replacing
# structural words wrecks the sentence instead of teaching anything.
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can", "did",
    "do", "does", "for", "from", "get", "give", "go", "had", "has", "have", "he",
    "her", "him", "his", "how", "i", "if", "in", "is", "it", "its", "make", "me",
    "my", "no", "not", "of", "on", "one", "or", "our", "out", "put", "said", "say",
    "she", "so", "take", "than", "that", "the", "their", "them", "then", "there",
    "these", "they", "this", "to", "up", "us", "was", "we", "were", "what", "when",
    "which", "who", "will", "with", "would", "you", "your",
}

MIN_SYNONYM_LENGTH = 4
DEFAULT_RATE = 0.05
MAX_INPUT_CHARS = 20000

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z'-]*")


@lru_cache(maxsize=1)
def _synonym_index() -> dict[str, list[tuple[int, str, str, str]]]:
    """``common word -> [(word_id, exam_word, bengali, english_meaning), ...]``.

    Cached for the process: the word bank is static between imports.
    """
    index: dict[str, list[tuple[int, str, str, str]]] = {}
    rows = Word.objects.exclude(synonyms=[]).values(
        "id", "english", "bengali_meaning", "english_meaning", "synonyms"
    )

    for row in rows:
        for synonym in row["synonyms"] or []:
            key = (synonym or "").strip().lower()
            # Multi-word synonyms and stopwords are not safe to swap inline.
            if (
                len(key) < MIN_SYNONYM_LENGTH
                or " " in key
                or key in STOPWORDS
                or key == row["english"].lower()
            ):
                continue
            index.setdefault(key, []).append(
                (row["id"], row["english"], row["bengali_meaning"], row["english_meaning"])
            )
    return index


def clear_cache() -> None:
    """Call after importing new words so the index is rebuilt."""
    _synonym_index.cache_clear()


def _match_case(source: str, replacement: str) -> str:
    if source.isupper():
        return replacement.upper()
    if source[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def transform(
    text: str,
    rate: float = DEFAULT_RATE,
    seed: int | None = None,
    lang: str = MeaningLanguage.BENGALI,
) -> dict:
    """Swap ``rate`` of eligible words for their exam-level equivalents.

    Returns the annotated HTML plus the list of swaps, so the caller can show
    a key and record which words the learner met.
    """
    text = (text or "")[:MAX_INPUT_CHARS]
    if not text.strip():
        return {"html": "", "swaps": [], "word_count": 0, "swap_count": 0}

    index = _synonym_index()
    rng = random.Random(seed)

    # Pass 1: find every position we *could* swap.
    candidates = []
    for match in TOKEN_RE.finditer(text):
        token = match.group(0)
        entries = index.get(token.lower())
        if entries:
            candidates.append((match.start(), match.end(), token, entries))

    total_words = len(TOKEN_RE.findall(text))
    target = max(1, round(total_words * rate)) if candidates else 0

    # Spread the swaps out rather than clustering them at the start.
    chosen = sorted(rng.sample(candidates, k=min(target, len(candidates))))

    # Pass 2: rebuild the text, replacing only the chosen positions.
    parts: list[str] = []
    swaps: list[dict] = []
    cursor = 0
    seen_words: set[int] = set()

    for start, end, token, entries in chosen:
        word_id, english, bengali, english_meaning = rng.choice(entries)
        meaning = english_meaning if lang == MeaningLanguage.ENGLISH else bengali
        meaning = meaning or bengali or english_meaning
        parts.append(_escape(text[cursor:start]))
        replacement = _match_case(token, english)

        parts.append(
            f'<button type="button" class="ambient-word" '
            f'data-word-id="{word_id}" '
            f'data-original="{_attr(token)}" '
            f'data-bengali="{_attr(meaning)}" '
            f'data-english="{_attr(english)}">{_escape(replacement)}</button>'
        )
        cursor = end

        if word_id not in seen_words:
            seen_words.add(word_id)
            swaps.append(
                {
                    "id": word_id,
                    "original": token.lower(),
                    "english": english,
                    "bengali": meaning,
                }
            )

    parts.append(_escape(text[cursor:]))

    return {
        "html": "".join(parts).replace("\n\n", "</p><p>").replace("\n", "<br>"),
        "swaps": swaps,
        "word_count": total_words,
        "swap_count": len(chosen),
    }


def _escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _attr(value: str) -> str:
    return _escape(value).replace('"', "&quot;")

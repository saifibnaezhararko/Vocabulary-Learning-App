"""Confusable word pairs — the trap words that cost real exam marks.

*ingenious* vs *ingenuous*, *prescribe* vs *proscribe*, *venal* vs *venial*:
pairs that look nearly identical but mean different — sometimes opposite —
things. Flat flashcard review actively hides this problem, because you never
see the two words side by side. This finds them and drills them head-to-head.

Pairs are discovered from the bank itself: near-identical spelling, but
meanings that are not synonyms of each other.
"""

from __future__ import annotations

from functools import lru_cache

from apps.vocabulary.models import MeaningLanguage, Word

MIN_LENGTH = 5
MAX_EDIT_DISTANCE = 2
# Below this shared-prefix length the pair rarely looks confusable in practice.
MIN_SHARED_PREFIX = 3


def _edit_distance(a: str, b: str, cap: int) -> int:
    """Levenshtein distance, abandoned early once it exceeds ``cap``."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1

    previous = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        current = [i]
        best = i
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            value = min(
                previous[j] + 1,       # deletion
                current[j - 1] + 1,    # insertion
                previous[j - 1] + cost # substitution
            )
            current.append(value)
            best = min(best, value)
        if best > cap:
            return cap + 1
        previous = current
    return previous[-1]


def _shared_prefix(a: str, b: str) -> int:
    count = 0
    for ch_a, ch_b in zip(a, b):
        if ch_a != ch_b:
            break
        count += 1
    return count


@lru_cache(maxsize=1)
def find_pairs(limit: int = 80) -> list[dict]:
    """Near-identical spellings with genuinely different meanings."""
    rows = list(
        Word.objects.filter(is_public=True)
        .exclude(bengali_meaning="")
        .values("id", "english", "bengali_meaning", "english_meaning", "synonyms")
    )
    # One row per headword: the same word can legitimately sit in two tracks,
    # and without this the same pair surfaces twice.
    by_headword: dict[str, dict] = {}
    for row in rows:
        if len(row["english"]) >= MIN_LENGTH:
            by_headword.setdefault(row["english"].lower(), row)
    rows = list(by_headword.values())

    # Bucket by length so we only compare plausible candidates.
    buckets: dict[int, list[dict]] = {}
    for row in rows:
        buckets.setdefault(len(row["english"]), []).append(row)

    seen: set[tuple[int, int]] = set()
    pairs: list[dict] = []

    for length, bucket in buckets.items():
        neighbours = bucket + buckets.get(length + 1, []) + buckets.get(length + 2, [])
        for i, left in enumerate(bucket):
            left_word = left["english"].lower()
            for right in neighbours[i + 1 :]:
                right_word = right["english"].lower()
                if left_word == right_word:
                    continue

                key = tuple(sorted((left["id"], right["id"])))
                if key in seen:
                    continue

                if _shared_prefix(left_word, right_word) < MIN_SHARED_PREFIX:
                    continue

                distance = _edit_distance(left_word, right_word, MAX_EDIT_DISTANCE)
                if distance > MAX_EDIT_DISTANCE:
                    continue

                # If they are synonyms of each other the confusion is harmless.
                left_syn = {s.lower() for s in (left["synonyms"] or [])}
                right_syn = {s.lower() for s in (right["synonyms"] or [])}
                if right_word in left_syn or left_word in right_syn:
                    continue
                if left_syn & right_syn:
                    continue

                seen.add(key)
                pairs.append(
                    {
                        "distance": distance,
                        "left": left,
                        "right": right,
                    }
                )

    # Closest spellings first — those are the ones that actually catch people.
    pairs.sort(key=lambda p: (p["distance"], p["left"]["english"]))
    return pairs[:limit]


def clear_cache() -> None:
    find_pairs.cache_clear()


def _pick(row: dict, lang: str) -> str:
    if lang == MeaningLanguage.ENGLISH:
        return row["english_meaning"] or row["bengali_meaning"]
    return row["bengali_meaning"] or row["english_meaning"]


def _pick_other(row: dict, lang: str) -> str:
    if lang == MeaningLanguage.ENGLISH:
        return row["bengali_meaning"]
    return row["english_meaning"]


def quiz_items(limit: int = 12, lang: str = MeaningLanguage.BENGALI) -> list[dict]:
    """Build head-to-head questions: given a meaning, pick the right twin."""
    import random

    pairs = find_pairs()
    if not pairs:
        return []

    chosen = random.sample(pairs, k=min(limit, len(pairs)))
    items = []
    for pair in chosen:
        # Ask about one side at random so the answer position is unpredictable.
        target, other = (
            (pair["left"], pair["right"])
            if random.random() < 0.5
            else (pair["right"], pair["left"])
        )
        options = [target["english"], other["english"]]
        random.shuffle(options)
        items.append(
            {
                "id": target["id"],
                "prompt": _pick(target, lang),
                "bengali": _pick_other(target, lang),
                "answer": target["english"],
                "options": options,
                "other_meaning": _pick(other, lang),
                "other": other["english"],
            }
        )
    return items

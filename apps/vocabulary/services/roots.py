"""Group the word bank into Latin/Greek root families.

Learning ``bene-`` once gives you benefit, benign, benevolent and benefactor,
which is why root study outperforms flat memorisation on GRE-style tests.
Matching is a plain substring test against the headword, so the patterns in
``word_roots.ROOTS`` have to be specific enough not to over-collect.
"""

from apps.vocabulary.data.word_roots import ROOTS
from apps.vocabulary.models import Word

MIN_FAMILY = 2


def _matches(word_lower: str, patterns: list[str]) -> bool:
    return any(pattern in word_lower for pattern in patterns)


def root_families(limit_per_root: int = 14) -> list[dict]:
    """Every root that actually has words behind it, richest family first."""
    words = list(
        Word.objects.filter(is_public=True).values(
            "id", "english", "bengali_meaning", "english_meaning"
        )
    )

    families = []
    for entry in ROOTS:
        matched = [w for w in words if _matches(w["english"].lower(), entry["patterns"])]
        if len(matched) < MIN_FAMILY:
            continue
        matched.sort(key=lambda w: w["english"].lower())
        families.append(
            {
                "root": entry["root"],
                "origin": entry["origin"],
                "meaning": entry["meaning"],
                "gloss": entry["gloss"],
                "total": len(matched),
                "words": matched[:limit_per_root],
                "more": max(len(matched) - limit_per_root, 0),
            }
        )

    families.sort(key=lambda f: (-f["total"], f["root"]))
    return families


def roots_for_word(english: str) -> list[dict]:
    """The root entries a single headword belongs to — shown on word detail."""
    lowered = english.lower()
    return [
        {
            "root": entry["root"],
            "origin": entry["origin"],
            "meaning": entry["meaning"],
            "gloss": entry["gloss"],
        }
        for entry in ROOTS
        if _matches(lowered, entry["patterns"])
    ]

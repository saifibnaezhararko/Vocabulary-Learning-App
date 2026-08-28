"""User-submitted words: a private personal copy, pending catalog review.

A learner who can't find a word gets it added to their own account right
away — a real ``Word`` row, just parked in a private pack so it never shows
up outside their own search results, flashcards or review queue. Staff
review it in the Django admin and publish it (``is_public=True``) to fold it
into the shared dictionary for everyone.
"""

from apps.vocabulary.models import PackCategory, Word, WordPack

# Placed far past any real pack's order for its category so it can never
# collide with a curated pack — and it stays out of every browsing surface
# anyway, since the pack itself is inactive.
_PERSONAL_ORDER_BASE = 100_000


def personal_pack_for(user) -> WordPack:
    """The single private pack holding one user's own word submissions."""
    pack, _ = WordPack.objects.get_or_create(
        slug=f"personal-{user.pk}",
        defaults={
            "title": "My added words",
            "category": PackCategory.BASIC,
            "order": _PERSONAL_ORDER_BASE + user.pk,
            "is_active": False,
            "unlock_threshold": 0,
            "description": "Words you added yourself, pending review before they join the shared dictionary.",
        },
    )
    return pack


def find_public_word(english: str) -> Word | None:
    """A live catalog word matching ``english``, case-insensitively."""
    english = (english or "").strip()
    if not english:
        return None
    return (
        Word.objects.filter(is_public=True, english__iexact=english)
        .select_related("pack")
        .first()
    )


def find_own_submission(user, english: str) -> Word | None:
    """A word this user already added themselves, whatever its review state."""
    english = (english or "").strip()
    if not english:
        return None
    return Word.objects.filter(owner=user, english__iexact=english).first()


def submit_word(
    user,
    *,
    english: str,
    bengali_meaning: str,
    english_meaning: str = "",
    pronunciation: str = "",
    part_of_speech: str,
    example_sentence: str = "",
) -> Word:
    """Create the user's private copy of a new word, pending catalog review."""
    return Word.objects.create(
        pack=personal_pack_for(user),
        owner=user,
        is_public=False,
        english=english.strip(),
        pronunciation=pronunciation.strip(),
        english_meaning=english_meaning.strip(),
        bengali_meaning=bengali_meaning.strip(),
        part_of_speech=part_of_speech,
        example_sentences=[example_sentence.strip()] if example_sentence.strip() else [],
        order_in_pack=1,
    )

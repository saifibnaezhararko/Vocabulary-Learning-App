"""Magoosh-style flashcard decks.

Magoosh's vocabulary app is deliberately simpler than an SRS grader: a deck is
a fixed set of words, every card has a *level*, and you answer one of two
questions — "knew it" or "didn't know". Knowing a card bumps it up a level and
retires it from the round; missing it drops it back to level 1 and the card
reappears a few cards later, so a round does not end until you have actually
seen the hard ones again. Five levels means mastered, and the deck screen is
just that count against the deck size.

That ladder lives in ``UserWordSRS.box`` next to the SM-2 numbers rather than
in its own model: one word, one knowledge record. The box drives the deck
progress bars; the SM-2 fields still decide when a word comes back in the
Review queue, so a flashcard round feeds the rest of the app for free.
"""

from datetime import timedelta

from django.db.models import Count, F, Q
from django.utils import timezone

from apps.vocabulary.models import (
    Bookmark,
    MeaningLanguage,
    UserWordSRS,
    Word,
    WordPack,
    XPSource,
)
from apps.vocabulary.services.activity import record_activity
from apps.vocabulary.services.gamification import XP_CORRECT, XP_WRONG, award_xp
from apps.vocabulary.services.srs import RATING_QUALITY, update_srs
from apps.vocabulary.services.unlock import get_pack_list_with_status

# Five knows to master a card, matching Magoosh's five-level ladder.
MASTERY_BOX = 5

# A missed card comes back inside the same round, so the same word can be
# graded twice within a minute. The box moves every time — that repeat is the
# whole point — but the SM-2 schedule, XP and streak only count the first
# grade, so drilling a card cannot inflate its interval or farm XP.
REGRADE_COOLDOWN = timedelta(seconds=45)

# How many cards a round holds. Magoosh decks are 50; a shorter default keeps
# a round to a few minutes on a phone.
SESSION_SIZES = (10, 20, 30, 50)
DEFAULT_SESSION_SIZE = 20

# Virtual decks — not packs, but the same card screen.
QUICK_SETS = {
    "due": {
        "title": "Due today",
        "icon": "⟳",
        "subtitle": "Ready for another look.",
    },
    "starred": {
        "title": "Starred",
        "icon": "★",
        "subtitle": "Words you bookmarked.",
    },
    "weak": {
        "title": "Trouble words",
        "icon": "⚠",
        "subtitle": "The ones you keep missing.",
    },
    "mine": {
        "title": "My added words",
        "icon": "➕",
        "subtitle": "Words you submitted, live or pending review.",
    },
}


def box_label(box: int) -> str:
    if box >= MASTERY_BOX:
        return "Mastered"
    if box == 0:
        return "New"
    return f"Level {box}"


# ------------------------------------------------------------------ counting


def _count_boxes(user, word_filter: Q) -> dict:
    """Mastered / learning counts for the words matched by ``word_filter``."""
    row = UserWordSRS.objects.filter(user=user).filter(word_filter).aggregate(
        mastered=Count("pk", filter=Q(box__gte=MASTERY_BOX)),
        learning=Count("pk", filter=Q(box__gt=0, box__lt=MASTERY_BOX)),
    )
    return {"mastered": row["mastered"] or 0, "learning": row["learning"] or 0}


def _shape(total: int, mastered: int, learning: int) -> dict:
    mastered = min(mastered, total)
    learning = min(learning, max(total - mastered, 0))
    return {
        "total": total,
        "mastered": mastered,
        "learning": learning,
        "unseen": max(total - mastered - learning, 0),
        "percent": round(100 * mastered / total) if total else 0,
        "remaining": max(total - mastered, 0),
    }


def stats_for_words(user, word_ids) -> dict:
    """Deck progress for an explicit list of words."""
    word_ids = list(word_ids)
    counts = _count_boxes(user, Q(word_id__in=word_ids))
    return _shape(len(word_ids), counts["mastered"], counts["learning"])


def deck_board(user, category: str | None = None) -> list[dict]:
    """Every pack as a flashcard deck, with its mastery split and lock state."""
    listing = get_pack_list_with_status(user, category=category)
    pack_ids = [item["pack"].id for item in listing]

    totals = dict(
        Word.objects.filter(pack_id__in=pack_ids)
        .values_list("pack_id")
        .annotate(n=Count("id"))
    )
    rows = (
        UserWordSRS.objects.filter(user=user, word__pack_id__in=pack_ids)
        .values("word__pack_id")
        .annotate(
            mastered=Count("pk", filter=Q(box__gte=MASTERY_BOX)),
            learning=Count("pk", filter=Q(box__gt=0, box__lt=MASTERY_BOX)),
        )
    )
    by_pack = {r["word__pack_id"]: r for r in rows}

    decks = []
    for item in listing:
        pack = item["pack"]
        row = by_pack.get(pack.id, {})
        decks.append(
            {
                "pack": pack,
                "unlocked": item["unlocked"],
                "stats": _shape(
                    totals.get(pack.id, 0),
                    row.get("mastered", 0),
                    row.get("learning", 0),
                ),
            }
        )
    return decks


def quick_sets(user) -> list[dict]:
    """The three virtual decks, with their current size."""
    result = []
    for key, meta in QUICK_SETS.items():
        words = _quick_set_words(user, key)
        result.append({"key": key, "count": len(words), **meta})
    return result


# ------------------------------------------------------------ deck selection


def _quick_set_words(user, key: str) -> list[int]:
    """Word ids behind a virtual deck, newest-need first."""
    if key == "due":
        return list(
            UserWordSRS.objects.filter(user=user, next_review_at__lte=timezone.now())
            .order_by("next_review_at")
            .values_list("word_id", flat=True)[:200]
        )
    if key == "starred":
        return list(
            Bookmark.objects.filter(user=user)
            .order_by("-created_at")
            .values_list("word_id", flat=True)[:200]
        )
    if key == "weak":
        return list(
            UserWordSRS.objects.filter(user=user, total_reviews__gte=3)
            .filter(total_correct__lt=F("total_reviews") * 0.6)
            .order_by("total_correct", "-total_reviews")
            .values_list("word_id", flat=True)[:200]
        )
    if key == "mine":
        return list(
            Word.objects.filter(owner=user).order_by("-id").values_list("id", flat=True)[:200]
        )
    return []


def resolve_deck(user, deck_slug: str | None, set_key: str | None) -> dict | None:
    """Turn the query string into a deck: a pack, or one of the quick sets.

    Returns ``None`` when neither names anything real, so the view can 404
    instead of silently studying a random pile of words.
    """
    if deck_slug:
        pack = WordPack.objects.filter(slug=deck_slug, is_active=True).first()
        if not pack:
            return None
        words = list(pack.words.all())
        return {
            "key": f"deck={pack.slug}",
            "pack": pack,
            "title": pack.title,
            "eyebrow": pack.get_category_display(),
            "subtitle": pack.description,
            "words": words,
        }

    meta = QUICK_SETS.get(set_key or "")
    if not meta:
        return None

    ids = _quick_set_words(user, set_key)
    words = list(Word.objects.filter(id__in=ids).select_related("pack"))
    order = {word_id: i for i, word_id in enumerate(ids)}
    words.sort(key=lambda w: order.get(w.id, 0))
    return {
        "key": f"set={set_key}",
        "pack": None,
        "title": meta["title"],
        "eyebrow": "Quick deck",
        "subtitle": meta["subtitle"],
        "words": words,
    }


def session_cards(user, words: list[Word], size: int) -> tuple[list[Word], bool]:
    """The next ``size`` cards of a deck: least-known first.

    Returns the cards and whether we fell back to already-mastered words —
    which is what happens once you have finished a deck and want another pass.
    """
    boxes = dict(
        UserWordSRS.objects.filter(user=user, word__in=words).values_list("word_id", "box")
    )
    for word in words:
        word.box = boxes.get(word.id, 0)

    unmastered = [w for w in words if w.box < MASTERY_BOX]
    revising = not unmastered
    pool = words if revising else unmastered

    # Lowest box first, then deck order: you meet new words in the order the
    # pack author wrote them, and the ones you are shakiest on come first.
    pool = sorted(pool, key=lambda w: (w.box, w.order_in_pack, w.id))
    return pool[:size], revising


def card_payload(
    user, cards: list[Word], lang: str = MeaningLanguage.BENGALI
) -> list[dict]:
    starred = set(
        Bookmark.objects.filter(user=user, word__in=cards).values_list("word_id", flat=True)
    )
    payload = []
    for word in cards:
        payload.append(
            {
                "id": word.id,
                "english": word.english,
                "pronunciation": word.pronunciation,
                "pos": word.get_part_of_speech_display(),
                "bengali": word.meaning_for(lang),
                "meaning": word.other_meaning_for(lang),
                "synonyms": (word.synonyms or [])[:6],
                "antonyms": (word.antonyms or [])[:4],
                "examples": (word.example_sentences or [])[:2],
                "pack": word.pack.title,
                "box": getattr(word, "box", 0),
                "starred": word.id in starred,
                "url": f"/words/{word.id}/",
            }
        )
    return payload


# -------------------------------------------------------------------- grading


def grade_card(user, word: Word, knew: bool) -> dict:
    """Apply one "Knew it" / "Didn't know" tap.

    The box always moves. The SM-2 schedule, the streak and XP only move when
    this word has not already been graded in the last ``REGRADE_COOLDOWN`` —
    otherwise the repeat of a missed card inside the same round would count as
    a second real review.
    """
    srs, created = UserWordSRS.objects.get_or_create(user=user, word=word)

    was = srs.box
    # A miss drops the card back to level 1 rather than to zero: you have met
    # the word now, and "unseen" should keep meaning unseen on the deck screen.
    srs.box = min(MASTERY_BOX, was + 1) if knew else 1

    counts = (
        created
        or srs.last_reviewed_at is None
        or timezone.now() - srs.last_reviewed_at > REGRADE_COOLDOWN
    )
    if counts:
        update_srs(srs, is_correct=knew, quality=RATING_QUALITY["good" if knew else "again"])
    srs.save()

    xp = 0
    if counts:
        record_activity(user, correct=knew)
        xp = XP_CORRECT if knew else XP_WRONG
        award_xp(user, xp, XPSource.REVIEW)

    return {
        "box": srs.box,
        "was": was,
        "mastered": srs.box >= MASTERY_BOX,
        "just_mastered": knew and srs.box >= MASTERY_BOX and was < MASTERY_BOX,
        "label": box_label(srs.box),
        "xp": xp,
        "counted": counts,
    }


def reset_deck(user, words: list[Word]) -> int:
    """Send a whole deck back to level 0 — Magoosh's 'reset deck' button.

    Only the box is cleared; the SM-2 history stays, so resetting a deck
    replays the cards without lying about how well you have known them.
    """
    return UserWordSRS.objects.filter(user=user, word__in=words).update(box=0)

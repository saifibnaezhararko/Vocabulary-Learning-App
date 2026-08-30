"""Picture Vocab: drill the hardest words by matching a photo to the word.

C1/C2 vocabulary (the GRE/IELTS packs) is exactly the vocabulary that is
hardest to picture, which is the point — forcing a concrete image onto an
abstract word is a memory hook flat flashcards don't give you.

Photos come from Pexels and are cached forever per word in ``WordImage``,
including the "we searched and found nothing" result, so a word is never
re-queried once it's been checked. The photo itself is downloaded once into
MEDIA_ROOT and served from there, so neither the server nor a learner's
browser keeps re-fetching it from Pexels. Without ``PEXELS_API_KEY`` set,
every lookup is a cache-only no-op and the feature reports itself unavailable
— same graceful-degradation shape as ``services/ai.py``.
"""

from __future__ import annotations

import logging
import os
import random
import re

from django.core.files.base import ContentFile
from django.utils import timezone
from django.utils.text import slugify

from apps.vocabulary.models import PackCategory, UserWordSRS, Word, WordImage
from apps.vocabulary.services.ai import visual_query_for

logger = logging.getLogger(__name__)

SEARCH_URL = "https://api.pexels.com/v1/search"
PHOTO_URL = "https://api.pexels.com/v1/photos/{photo_id}"
# Long enough for a full stock-photo caption, short enough to stay a hint.
HINT_CHARS = 140
# Matches WordImage.caption's max_length.
CAPTION_CHARS = 200
REQUEST_TIMEOUT = 5
DOWNLOAD_TIMEOUT = 15
MAX_IMAGE_BYTES = 5 * 1024 * 1024
# How many results to consider before giving up on a query being photographable.
CANDIDATES = 15
# A miss can cost one Pexels call per candidate query, so rounds are served
# from the cache and top themselves up gently rather than blocking the page.
# ``warm_picture_cache`` is what actually fills the cache.
MAX_NEW_LOOKUPS = 2

# The existing pack categories closest to CEFR C1/C2: the exam packs meant
# for advanced, abstract vocabulary. There's no dedicated CEFR field on Word.
HARD_CATEGORIES = [PackCategory.GRE, PackCategory.IELTS]

_key_checked = False
_api_key = ""


def is_available() -> bool:
    return bool(_get_key())


def _get_key() -> str:
    global _key_checked, _api_key
    if not _key_checked:
        _key_checked = True
        _api_key = os.getenv("PEXELS_API_KEY", "")
        if not _api_key:
            logger.info("PEXELS_API_KEY not set — Picture Vocab has no photos to show.")
    return _api_key


def _search(query: str) -> dict | None:
    """First Pexels result that is actually *about* ``query``, else None.

    Pexels always returns something for a searchable term, ranked by loose
    relevance with no guarantee — "clamorous" comes back with a seashell,
    "plot" with an aerial view of land. Since a picture that doesn't match the
    meaning teaches the wrong thing, each candidate is checked against its own
    caption and only kept when the caption really mentions the concept.
    """
    key = _get_key()
    if not key or not query:
        return None

    try:
        import requests

        response = requests.get(
            SEARCH_URL,
            params={"query": query, "per_page": CANDIDATES, "orientation": "landscape"},
            headers={"Authorization": key},
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        photos = response.json().get("photos") or []
    except Exception:  # noqa: BLE001 — a flaky network call must never break the drill
        logger.exception("Pexels search failed for %r; treating as no photo.", query)
        return None

    terms = [t for t in re.findall(r"[a-z]+", query.lower()) if len(t) > 3]
    for photo in photos:
        caption = photo.get("alt") or ""
        if not any(_caption_mentions(caption, term) for term in terms):
            continue
        return {
            "url": photo["src"]["large"],
            "caption": caption,
            "photographer": photo.get("photographer", ""),
            "photographer_url": photo.get("photographer_url", ""),
            "pexels_url": photo.get("url", ""),
        }
    return None


def _inflections(term: str) -> str:
    """A regex matching ``term`` and the endings it is likely to carry."""
    stem = term[:-1] if term.endswith("e") else term
    return rf"\b{re.escape(stem)}(e?[sd]|ing|ly|ness)?\b"


def _caption_mentions(caption: str, term: str) -> bool:
    """Whether ``caption`` describes ``term``, allowing simple inflections.

    Capitalised occurrences are ignored: they are place, brand and person
    names rather than descriptions, and matching them is how a shop sign
    reading "Maison Bigot" got picked for *chauvinist*.
    """
    for match in re.finditer(_inflections(term), caption, flags=re.IGNORECASE):
        if match.group()[0].islower():
            return True
    return False


def _download(url: str) -> ContentFile | None:
    """Fetch the photo's bytes, or None if it isn't a sane image to keep."""
    try:
        import requests

        response = requests.get(url, timeout=DOWNLOAD_TIMEOUT, stream=True)
        response.raise_for_status()
        if not response.headers.get("content-type", "").startswith("image/"):
            return None

        chunks, total = [], 0
        for chunk in response.iter_content(64 * 1024):
            total += len(chunk)
            if total > MAX_IMAGE_BYTES:
                logger.warning("Photo at %s exceeds %d bytes; skipping.", url, MAX_IMAGE_BYTES)
                return None
            chunks.append(chunk)
    except Exception:  # noqa: BLE001 — a failed download just means we serve the remote URL
        logger.exception("Could not download %s; will fall back to the Pexels URL.", url)
        return None

    return ContentFile(b"".join(chunks))


def store_file(image: WordImage) -> bool:
    """Download ``image``'s photo into MEDIA_ROOT. True when a file was saved.

    Idempotent: a row that already has its file, or never had a photo, is left
    alone, so this is safe to run repeatedly over the whole table.
    """
    if image.image or not image.photo_url:
        return False

    content = _download(image.photo_url)
    if content is None:
        return False

    image.image.save(f"{slugify(image.word.english)}-{image.word_id}.jpg", content, save=True)
    return True


def store_caption(image: WordImage) -> bool:
    """Fill in the caption of a row cached before captions were kept.

    Asks Pexels for the one photo already stored rather than re-running the
    search, so the caption belongs to the picture on screen and not to
    whatever that query ranks first today. Where the lookup can't happen — no
    key, no network — the caption is rebuilt from the slug in ``pexels_url``,
    which Pexels itself derives from that caption.

    Idempotent: a row that already has a caption, or never had a photo, is
    left alone, so this is safe to run over the whole table repeatedly.
    """
    if image.caption or not image.pexels_url:
        return False

    match = re.search(r"-(\d+)/?$", image.pexels_url)
    photo_id = match.group(1) if match else ""
    caption = _fetch_caption(photo_id) or _caption_from_slug(image.pexels_url)
    if not caption:
        return False

    image.caption = caption[:CAPTION_CHARS]
    image.save(update_fields=["caption"])
    return True


def _fetch_caption(photo_id: str) -> str:
    key = _get_key()
    if not key or not photo_id:
        return ""

    try:
        import requests

        response = requests.get(
            PHOTO_URL.format(photo_id=photo_id),
            headers={"Authorization": key},
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        return response.json().get("alt") or ""
    except Exception:  # noqa: BLE001 — the slug fallback covers a failed lookup
        logger.exception("Could not read the caption of photo %s.", photo_id)
        return ""


def _caption_from_slug(pexels_url: str) -> str:
    """Read the caption back out of a Pexels URL.

    "…/photo/dramatic-mountain-peak-36070381/" -> "dramatic mountain peak".
    """
    slug = pexels_url.rstrip("/").rsplit("/", 1)[-1]
    return " ".join(slug.split("-")[:-1])


def _hint(image: WordImage) -> str:
    """``image``'s caption as a hint to show under the photo.

    A stock photo of an abstraction is ambiguous by itself — a butterfly on a
    stalk of grass could be prompting *ephemeral*, *delicate* or *fauna* — so
    the drill is guesswork without a line saying what the photo is of. Pexels
    already ships that line as the photo's caption, which is the same text the
    photo was matched on, so it describes the meaning rather than the scene.

    The answer word is blanked out where it appears: captions are written by
    contributors, not by us, and one that spells out the word being tested
    would hand over an option from the list.
    """
    caption = " ".join((image.caption or "").split())
    if not caption:
        return ""

    caption = _mask(caption, image.word.english)
    if len(caption) > HINT_CHARS:
        caption = caption[:HINT_CHARS].rsplit(" ", 1)[0] + "…"
    return caption[0].upper() + caption[1:]


def _mask(caption: str, english: str) -> str:
    return re.sub(_inflections(english), "—", caption, flags=re.IGNORECASE)


def _serialise(image: WordImage) -> dict | None:
    if not image.photo_url:
        return None
    return {
        "url": image.display_url,
        "caption": _hint(image),
        "photographer": image.photographer,
        "photographer_url": image.photographer_url,
        "pexels_url": image.pexels_url,
    }


STOPWORDS = {
    "a", "an", "and", "the", "or", "of", "to", "in", "on", "at", "by", "for",
    "with", "as", "that", "which", "who", "is", "are", "be", "being", "been",
    "not", "very", "so", "such", "given", "made", "make", "makes", "having",
    "something", "someone", "one", "esp", "especially", "etc",
}


def _meaning_queries(word: Word) -> list[str]:
    """Search phrases derived from what the word *means*, best first.

    Stock-photo search is plain keyword matching, not semantic: searching an
    abstract word literally returns photos that merely share a substring —
    "aboveboard" matching a "welcome on board" floor sign, "fecund" matching
    an ant. Synonyms are the strongest signal here because they are single
    concrete words a photographer would actually tag ("craven" -> "cowardly",
    "lachrymose" -> "tearful"), so they lead; the definition's content words
    follow, and the word itself is deliberately never used.
    """
    queries = [s.strip() for s in (word.synonyms or [])[:2] if s and s.strip()]

    definition = (word.english_meaning or "").split(";")[0]
    content = [
        token
        for token in re.findall(r"[a-z]+", definition.lower())
        if token not in STOPWORDS and len(token) > 2
    ]
    if content:
        queries.append(" ".join(content[:3]))

    return queries


def image_for(word: Word, use_ai: bool = False) -> dict | None:
    """The cached photo for ``word``, fetching and caching it on a first miss.

    Queries describe the word's meaning rather than its spelling — see
    ``_meaning_queries`` for why searching the word itself returns unrelated
    photos for exactly the abstract vocabulary this feature targets.

    ``use_ai`` adds a Gemini-written scene description as the first query,
    which disambiguates senses that keywords cannot ("becoming" the adjective
    versus plumbing fittings). It costs a call and a few seconds, so only the
    warming command turns it on; page requests stay on the free keyword path.
    """
    cached = WordImage.objects.filter(word=word).first()
    if cached is not None:
        return _serialise(cached)

    queries = _meaning_queries(word)
    if use_ai:
        ai_query = visual_query_for(word)
        if ai_query:
            queries.insert(0, ai_query)

    photo = None
    for query in queries:
        photo = _search(query)
        if photo is not None:
            break

    image = WordImage.objects.create(
        word=word,
        photo_url=photo["url"] if photo else "",
        caption=photo["caption"][:CAPTION_CHARS] if photo else "",
        photographer=photo["photographer"] if photo else "",
        photographer_url=photo["photographer_url"] if photo else "",
        pexels_url=photo["pexels_url"] if photo else "",
    )
    store_file(image)
    return _serialise(image)


def _hard_words(user, size: int, photographed: bool) -> list[Word]:
    """Words from the GRE/IELTS packs, the learner's due ones first.

    ``photographed`` selects between words already known to have a usable
    photo and words never looked up — kept separate because a round has to be
    built almost entirely from the former to load quickly.
    """
    pool = Word.objects.filter(
        is_public=True, pack__category__in=HARD_CATEGORIES
    ).select_related("pack")
    if photographed:
        pool = pool.filter(image__photo_url__gt="")
    else:
        pool = pool.filter(image__isnull=True)

    due_ids = list(
        UserWordSRS.objects.filter(user=user, next_review_at__lte=timezone.now())
        .values_list("word_id", flat=True)
    )
    words = list(pool.filter(id__in=due_ids).order_by("?")[:size])
    if len(words) < size:
        words += list(
            pool.exclude(id__in=[w.id for w in words]).order_by("?")[: size - len(words)]
        )
    random.shuffle(words)
    return words


def _distractor_pool(exclude_ids: list[int], limit: int = 60) -> list[str]:
    return list(
        Word.objects.filter(is_public=True, pack__category__in=HARD_CATEGORIES)
        .exclude(id__in=exclude_ids)
        .order_by("?")
        .values_list("english", flat=True)[:limit]
    )


def build_session(user, lang: str, size: int = 8) -> list[dict]:
    """Picture -> word MCQ cards, one per word that actually has a photo.

    Rounds are built from words already known to have a photo, so the page
    never waits on the network for its content. A couple of never-looked-up
    words are appended to grow the cache a little on each visit; run
    ``warm_picture_cache`` to fill it in bulk.
    """
    words = _hard_words(user, size, photographed=True)
    if len(words) < size:
        words += _hard_words(user, MAX_NEW_LOOKUPS, photographed=False)
    distractors = _distractor_pool([w.id for w in words])

    cards = []
    for word in words:
        if len(cards) >= size:
            break
        photo = image_for(word)
        if photo is None:
            continue

        others = [d for d in distractors if d != word.english]
        random.shuffle(others)
        options = others[:3] + [word.english]
        random.shuffle(options)

        cards.append(
            {
                "id": word.id,
                "english": word.english,
                "meaning": word.meaning_for(lang),
                "photo": photo,
                "options": options,
            }
        )
    return cards

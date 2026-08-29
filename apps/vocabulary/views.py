import csv
import json
import random
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from apps.vocabulary.models import (
    Bookmark,
    CustomCard,
    CustomDeck,
    DebateSession,
    GeneratedExample,
    MeaningLanguage,
    Mnemonic,
    MnemonicVote,
    PackCategory,
    PartOfSpeech,
    ReadingSession,
    SRSStatus,
    UserWordSRS,
    Word,
    WordPack,
    XPSource,
)
from apps.vocabulary.services.ai import (
    DEBATE_TOPICS,
    debate_turn,
    is_available as ai_is_available,
    personalised_examples,
)
from apps.vocabulary.services.ambient import transform as ambient_transform
from apps.vocabulary.services.confusables import (
    find_pairs as find_confusable_pairs,
    quiz_items as confusable_quiz,
)
from apps.vocabulary.services.flashcards import (
    DEFAULT_SESSION_SIZE,
    MASTERY_BOX,
    SESSION_SIZES,
    card_payload,
    deck_board,
    grade_card,
    quick_sets,
    reset_deck,
    resolve_deck,
    session_cards,
    stats_for_words,
)
from apps.vocabulary.services.forecast import at_risk_words, forecast_curve, readiness
from apps.vocabulary.services.activity import (
    active_days,
    current_streak,
    day_recap,
    heatmap,
    overall_stats,
    recent_days,
    record_activity,
    word_of_the_day,
    yesterday_recap,
)
from apps.vocabulary.services.gamification import (
    XP_CORRECT,
    XP_RUSH_PER_POINT,
    XP_WRONG,
    achievement_board,
    award_xp,
    check_daily_goal,
    get_profile,
    goal_progress,
    sync_achievements,
)
from apps.vocabulary.services import pictures
from apps.vocabulary.services.leaderboard import (
    board as leaderboard_board,
    normalise_period,
    tabs as leaderboard_tabs,
)
from apps.vocabulary.services.roots import root_families, roots_for_word
from apps.vocabulary.services.submissions import (
    find_own_submission,
    find_public_word,
    submit_word,
)
from apps.vocabulary.services.srs import (
    apply_rating,
    dashboard_buckets,
    get_due_words,
    update_custom_card,
    update_srs,
)
from apps.vocabulary.services.unlock import (
    get_pack_list_with_status,
    is_pack_unlocked,
    locked_response,
)

LOCKED_MESSAGE = "Complete the previous pack with at least 60% to unlock this pack."

DAILY_GOAL = 20


def _visible_word_or_404(request, word_id):
    """A word the requester is allowed to see: public, or their own private submission."""
    word = get_object_or_404(Word.objects.select_related("pack"), pk=word_id)
    if not word.is_public and word.owner_id != request.user.id:
        raise Http404("No such word")
    return word


def home(request):
    if request.user.is_authenticated:
        return redirect("vocabulary:dashboard")
    return render(
        request,
        "vocabulary/home.html",
        {
            "word_total": Word.objects.filter(is_public=True).count(),
            "pack_total": WordPack.objects.filter(is_active=True).count(),
            "sample_words": Word.objects.filter(is_public=True).order_by("?")[:6],
        },
    )


@login_required
def dashboard(request):
    buckets = dashboard_buckets(request.user)
    stats = overall_stats(request.user)
    profile = get_profile(request.user)
    sync_achievements(request.user)
    return render(
        request,
        "vocabulary/dashboard.html",
        {
            "buckets": buckets,
            "stats": stats,
            "due_words": get_due_words(request.user, limit=8),
            "bookmarks": Bookmark.objects.filter(user=request.user).select_related(
                "word", "word__pack"
            )[:6],
            "heatmap": heatmap(request.user),
            "streak": stats["current_streak"],
            "word_of_the_day": word_of_the_day(request.user),
            "flashback": yesterday_recap(request.user),
            "next_pack": _next_pack_for(request.user),
            "profile": profile,
            "level": profile.level_progress,
            "goal": goal_progress(request.user),
            "recent_badges": request.user.achievements.select_related("achievement")[:4],
            "week_board": leaderboard_board("weekly", request.user, limit=3),
        },
    )


def _next_pack_for(request_user):
    """The lowest-order unlocked pack the user has not yet passed."""
    for item in get_pack_list_with_status(request_user):
        progress = item["progress"]
        if item["unlocked"] and not (progress and progress.is_passed):
            return item
    return None


@login_required
def stats(request):
    days = recent_days(request.user, days=30)
    return render(
        request,
        "vocabulary/stats.html",
        {
            "stats": overall_stats(request.user),
            "days": days,
            "max_day": max((d["reviews"] for d in days), default=0),
            "heatmap": heatmap(request.user),
            "packs": [p for p in get_pack_list_with_status(request.user) if p["progress"] and p["progress"].attempts],
            "sessions": request.user.quiz_sessions.select_related("pack").filter(
                completed_at__isnull=False
            )[:10],
            "leeches": leech_words(request.user),
        },
    )


def leech_words(user, limit: int = 12):
    """Words the user keeps getting wrong — worth attacking deliberately.

    A "leech" in spaced-repetition jargon is a card that eats review time
    without ever sticking. Anything reviewed at least three times and still
    below 60% accuracy qualifies.
    """
    return (
        UserWordSRS.objects.filter(user=user, total_reviews__gte=3)
        .filter(total_correct__lt=F("total_reviews") * 0.6)
        .select_related("word", "word__pack")
        .order_by("total_correct", "-total_reviews")[:limit]
    )


@login_required
def pack_list(request):
    category = request.GET.get("category")
    packs = get_pack_list_with_status(request.user, category=category)
    counts = dict(
        WordPack.objects.filter(is_active=True)
        .values_list("category")
        .annotate(n=Count("id"))
    )
    return render(
        request,
        "vocabulary/pack_list.html",
        {
            "packs": packs,
            "categories": [(v, l, counts.get(v, 0)) for v, l in PackCategory.choices],
            "selected_category": category,
            "total_packs": len(packs),
        },
    )


@login_required
def pack_detail(request, slug):
    pack = get_object_or_404(WordPack, slug=slug, is_active=True)
    if not is_pack_unlocked(request.user, pack):
        return locked_response(request, pack)

    words = list(pack.words.all())
    bookmarked_ids = set(
        Bookmark.objects.filter(user=request.user, word__in=words).values_list(
            "word_id", flat=True
        )
    )
    statuses = dict(
        UserWordSRS.objects.filter(user=request.user, word__in=words).values_list(
            "word_id", "status"
        )
    )
    for word in words:
        word.is_bookmarked = word.id in bookmarked_ids
        word.srs_status = statuses.get(word.id, SRSStatus.NEW)

    progress = next(
        (i["progress"] for i in get_pack_list_with_status(request.user) if i["pack"].id == pack.id),
        None,
    )
    return render(
        request,
        "vocabulary/pack_detail.html",
        {
            "pack": pack,
            "words": words,
            "progress": progress,
            "studied": len(statuses),
            "has_antonyms": any(w.antonyms for w in words),
        },
    )


@login_required
def word_search(request):
    query = (request.GET.get("q") or "").strip()
    category = request.GET.get("category") or ""
    pos = request.GET.get("pos") or ""
    status = request.GET.get("status") or ""

    words = Word.objects.select_related("pack").filter(
        Q(is_public=True) | Q(owner=request.user)
    )
    if query:
        words = words.filter(
            Q(english__icontains=query)
            | Q(bengali_meaning__icontains=query)
            | Q(english_meaning__icontains=query)
        )
    if category:
        words = words.filter(pack__category=category)
    if pos:
        words = words.filter(part_of_speech=pos)

    if status == "bookmarked":
        words = words.filter(bookmarks__user=request.user)
    elif status in SRSStatus.values:
        words = words.filter(srs_records__user=request.user, srs_records__status=status)
    elif status == "untouched":
        words = words.exclude(srs_records__user=request.user)

    words = words.order_by("english")
    page = Paginator(words, 24).get_page(request.GET.get("page"))

    bookmarked_ids = set(
        Bookmark.objects.filter(user=request.user, word__in=page.object_list).values_list(
            "word_id", flat=True
        )
    )
    statuses = dict(
        UserWordSRS.objects.filter(user=request.user, word__in=page.object_list).values_list(
            "word_id", "status"
        )
    )
    for word in page.object_list:
        word.is_bookmarked = word.id in bookmarked_ids
        word.srs_status = statuses.get(word.id, SRSStatus.NEW)

    context = {
        "page_obj": page,
        "query": query,
        "categories": PackCategory.choices,
        "parts_of_speech": PartOfSpeech.choices,
        "statuses": SRSStatus.choices,
        "selected": {"category": category, "pos": pos, "status": status},
        "result_count": page.paginator.count,
    }
    if request.htmx:
        return render(request, "vocabulary/partials/word_results.html", context)
    return render(request, "vocabulary/word_search.html", context)


@login_required
def word_detail(request, word_id):
    word = _visible_word_or_404(request, word_id)
    if not is_pack_unlocked(request.user, word.pack):
        return locked_response(request, word.pack, word)

    word.is_bookmarked = Bookmark.objects.filter(user=request.user, word=word).exists()
    return render(
        request,
        "vocabulary/word_detail.html",
        {
            "word": word,
            "srs": UserWordSRS.objects.filter(user=request.user, word=word).first(),
            "related": Word.objects.filter(pack=word.pack).exclude(pk=word.pk).order_by("?")[:6],
            "roots": roots_for_word(word.english),
            **_mnemonic_context(request.user, word),
        },
    )


@login_required
def flashcard(request, word_id):
    word = _visible_word_or_404(request, word_id)
    if not is_pack_unlocked(request.user, word.pack):
        return locked_response(request, word.pack, word)

    return render(
        request,
        "vocabulary/partials/flashcard.html",
        {
            "word": word,
            "show_back": request.GET.get("flip") == "1",
            "show_rating": request.GET.get("rate") == "1",
        },
    )


@login_required
@require_POST
def rate_word(request, word_id):
    word = _visible_word_or_404(request, word_id)
    if not is_pack_unlocked(request.user, word.pack):
        return locked_response(request, word.pack, word)

    srs = apply_rating(request.user, word, request.POST.get("rating", ""))
    return render(
        request,
        "vocabulary/partials/rating_done.html",
        {"word": word, "srs": srs, "streak": current_streak(request.user)},
    )


@login_required
def review_due(request):
    due = list(get_due_words(request.user, limit=30))
    return render(
        request,
        "vocabulary/review_due.html",
        {"due_words": due, "total": len(due)},
    )


# ------------------------------------------------- Magoosh-style flashcards


@login_required
def flashcard_decks(request):
    """The deck shelf: every pack as a flashcard deck, plus the quick decks."""
    category = request.GET.get("category")
    decks = deck_board(request.user, category=category)

    unlocked = [d for d in decks if d["unlocked"]]
    summary = {
        "total": sum(d["stats"]["total"] for d in unlocked),
        "mastered": sum(d["stats"]["mastered"] for d in unlocked),
        "learning": sum(d["stats"]["learning"] for d in unlocked),
    }
    summary["percent"] = (
        round(100 * summary["mastered"] / summary["total"]) if summary["total"] else 0
    )

    counts = dict(
        WordPack.objects.filter(is_active=True).values_list("category").annotate(n=Count("id"))
    )
    return render(
        request,
        "vocabulary/flashcard_decks.html",
        {
            "decks": decks,
            "quick_sets": quick_sets(request.user),
            "categories": [(v, l, counts.get(v, 0)) for v, l in PackCategory.choices],
            "selected_category": category,
            "summary": summary,
            "mastery_box": MASTERY_BOX,
        },
    )


def _resolve_or_404(request):
    deck = resolve_deck(request.user, request.GET.get("deck"), request.GET.get("set"))
    if deck is None:
        raise Http404("No such flashcard deck")
    return deck


@login_required
def flashcard_study(request):
    """One round of cards from a deck — flip, self-grade, repeat the misses."""
    deck = _resolve_or_404(request)
    if deck["pack"] and not is_pack_unlocked(request.user, deck["pack"]):
        return locked_response(request, deck["pack"])

    try:
        size = int(request.GET.get("size") or DEFAULT_SESSION_SIZE)
    except ValueError:
        size = DEFAULT_SESSION_SIZE
    size = min(max(size, 5), 100)

    cards, revising = session_cards(request.user, deck["words"], size)
    lang = get_profile(request.user).meaning_language
    return render(
        request,
        "vocabulary/flashcard_study.html",
        {
            "deck": deck,
            "pack": deck["pack"],
            "stats": stats_for_words(request.user, [w.id for w in deck["words"]]),
            "cards_json": json.dumps(
                card_payload(request.user, cards, lang), ensure_ascii=False
            ),
            "card_count": len(cards),
            "revising": revising,
            "size": size,
            "sizes": SESSION_SIZES,
            "mastery_box": MASTERY_BOX,
            "back_url": f"{reverse('vocabulary:flashcard_decks')}"
            + (f"?category={deck['pack'].category}" if deck["pack"] else ""),
        },
    )


@login_required
@require_POST
def flashcard_grade(request):
    """Record one Knew it / Didn't know tap."""
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "bad payload"}, status=400)

    word = Word.objects.filter(pk=payload.get("word_id")).select_related("pack").first()
    if not word:
        return JsonResponse({"error": "unknown word"}, status=404)
    if not word.is_public and word.owner_id != request.user.id:
        return JsonResponse({"error": "unknown word"}, status=404)
    if not is_pack_unlocked(request.user, word.pack):
        return JsonResponse({"error": "locked"}, status=403)

    return JsonResponse(grade_card(request.user, word, bool(payload.get("knew"))))


@login_required
@require_POST
def flashcard_finish(request):
    """End of a round: award the goal bonus, hand back badges and deck stats."""
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        payload = {}

    goal_hit = check_daily_goal(request.user)
    badges = sync_achievements(request.user)

    # Restate progress for the whole deck, not just the cards in this round —
    # "12 of 50 mastered" is the number the learner is actually tracking.
    deck = resolve_deck(request.user, request.GET.get("deck"), request.GET.get("set"))
    if deck:
        word_ids = [w.id for w in deck["words"]]
    else:
        word_ids = [i for i in (payload.get("word_ids") or [])[:200] if isinstance(i, int)]

    return JsonResponse(
        {
            "goal_hit": goal_hit,
            "streak": current_streak(request.user),
            "badges": [{"icon": b.icon, "title": b.title} for b in badges],
            "stats": stats_for_words(request.user, word_ids) if word_ids else None,
            "goal": goal_progress(request.user),
        }
    )


@login_required
@require_POST
def flashcard_reset(request):
    """Send a deck back to level 0 so it can be walked through again."""
    deck = _resolve_or_404(request)
    if deck["pack"] and not is_pack_unlocked(request.user, deck["pack"]):
        return locked_response(request, deck["pack"])

    reset_deck(request.user, deck["words"])
    messages.success(request, f"{deck['title']} reset — every card is back to level 0.")
    return redirect(f"{reverse('vocabulary:flashcard_study')}?{deck['key']}")


@login_required
def bookmark_list(request):
    bookmarks = (
        Bookmark.objects.filter(user=request.user)
        .select_related("word", "word__pack")
        .order_by("-created_at")
    )
    return render(request, "vocabulary/bookmark_list.html", {"bookmarks": bookmarks})


@login_required
@require_POST
def toggle_bookmark(request, word_id):
    word = _visible_word_or_404(request, word_id)
    bookmark, created = Bookmark.objects.get_or_create(user=request.user, word=word)
    if not created:
        bookmark.delete()

    if request.htmx:
        return render(
            request,
            "vocabulary/partials/bookmark_button.html",
            {"word": word, "bookmarked": created},
        )
    return redirect("vocabulary:pack_detail", slug=word.pack.slug)


@login_required
@require_POST
def save_bookmark_note(request, word_id):
    bookmark = get_object_or_404(Bookmark, user=request.user, word_id=word_id)
    bookmark.note = (request.POST.get("note") or "").strip()[:2000]
    bookmark.save(update_fields=["note"])
    return render(
        request,
        "vocabulary/partials/bookmark_note.html",
        {"bookmark": bookmark, "saved": True},
    )


# ------------------------------------------------------------ add a new word


@login_required
def word_add(request):
    if request.method == "POST":
        english = (request.POST.get("english") or "").strip()[:120]
        bengali_meaning = (request.POST.get("bengali_meaning") or "").strip()
        english_meaning = (request.POST.get("english_meaning") or "").strip()
        pronunciation = (request.POST.get("pronunciation") or "").strip()[:120]
        example_sentence = (request.POST.get("example_sentence") or "").strip()
        pos = request.POST.get("part_of_speech")
        part_of_speech = pos if pos in PartOfSpeech.values else PartOfSpeech.OTHER

        if not english or not bengali_meaning:
            messages.error(request, "A word needs at least an English spelling and a Bengali meaning.")
        else:
            existing = find_public_word(english)
            if existing:
                return render(
                    request,
                    "vocabulary/word_add.html",
                    {
                        "existing_word": existing,
                        "existing_bookmarked": Bookmark.objects.filter(
                            user=request.user, word=existing
                        ).exists(),
                        "parts_of_speech": PartOfSpeech.choices,
                        "form_values": request.POST,
                        "prefill_english": "",
                    },
                )

            own = find_own_submission(request.user, english)
            if own:
                messages.info(request, f"You already added “{own.english}” — see its status below.")
                return redirect("vocabulary:my_words")

            submit_word(
                request.user,
                english=english,
                bengali_meaning=bengali_meaning,
                english_meaning=english_meaning,
                pronunciation=pronunciation,
                part_of_speech=part_of_speech,
                example_sentence=example_sentence,
            )
            messages.success(
                request,
                "Added to your words — you can study it right away. It's queued for "
                "staff review to join the shared dictionary for everyone.",
            )
            return redirect("vocabulary:my_words")

    return render(
        request,
        "vocabulary/word_add.html",
        {
            "parts_of_speech": PartOfSpeech.choices,
            "prefill_english": request.GET.get("english", ""),
            "form_values": request.POST if request.method == "POST" else None,
        },
    )


@login_required
def my_words(request):
    words = Word.objects.filter(owner=request.user).select_related("pack").order_by("-id")
    return render(request, "vocabulary/my_words.html", {"words": words})


@login_required
@require_POST
def word_remove(request, word_id):
    word = get_object_or_404(Word, pk=word_id, owner=request.user, is_public=False)
    word.delete()
    messages.success(request, "Removed.")
    return redirect("vocabulary:my_words")


# ---------------------------------------------------------------- search API


@login_required
def search_api(request):
    """Backs the Ctrl+K command palette."""
    query = (request.GET.get("q") or "").strip()
    if len(query) < 2:
        return JsonResponse({"results": []})

    words = (
        Word.objects.filter(Q(is_public=True) | Q(owner=request.user))
        .filter(
            Q(english__istartswith=query)
            | Q(english__icontains=query)
            | Q(bengali_meaning__icontains=query)
            | Q(english_meaning__icontains=query)
        )
        .select_related("pack")
        .order_by("english")[:8]
    )

    lang = get_profile(request.user).meaning_language
    return JsonResponse(
        {
            "results": [
                {
                    "id": w.id,
                    "english": w.english,
                    "bengali": w.meaning_for(lang),
                    "url": f"/words/{w.id}/",
                }
                for w in words
            ]
        }
    )


# ------------------------------------------------------------- session games


def _session_words(user, scope: str, size: int) -> list[Word]:
    """Pick words for a timed game, biased toward what the user needs."""
    if scope == "due":
        ids = list(
            UserWordSRS.objects.filter(user=user, next_review_at__lte=timezone.now())
            .order_by("next_review_at")
            .values_list("word_id", flat=True)[: size * 2]
        )
        words = list(Word.objects.filter(id__in=ids).select_related("pack"))
    elif scope == "bookmarked":
        words = list(
            Word.objects.filter(bookmarks__user=user).select_related("pack")[: size * 2]
        )
    elif scope == "weak":
        ids = list(
            leech_words(user, limit=size * 2).values_list("word_id", flat=True)
        )
        words = list(Word.objects.filter(id__in=ids).select_related("pack"))
    elif scope in dict(PackCategory.choices):
        words = list(
            Word.objects.filter(pack__category=scope, is_public=True)
            .select_related("pack")
            .order_by("?")[: size * 2]
        )
    else:
        words = list(
            Word.objects.filter(is_public=True).select_related("pack").order_by("?")[: size * 2]
        )

    # Fall back to a random draw when the chosen scope is too thin to play.
    if len(words) < 4:
        words = list(
            Word.objects.filter(is_public=True).select_related("pack").order_by("?")[: size * 2]
        )

    random.shuffle(words)
    return words[:size]


def _meaning_pool(lang: str, limit: int = 220) -> list[str]:
    field = "english_meaning" if lang == MeaningLanguage.ENGLISH else "bengali_meaning"
    return list(
        Word.objects.filter(is_public=True)
        .exclude(**{field: ""})
        .order_by("?")
        .values_list(field, flat=True)[:limit]
    )


def _build_mcq_payload(words: list[Word], pool: list[str], lang: str) -> list[dict]:
    """word → four options in the learner's language, one of them right."""
    payload = []
    for word in words:
        answer = word.meaning_for(lang)
        distractors = [m for m in pool if m and m != answer]
        random.shuffle(distractors)
        options = distractors[:3] + [answer]
        random.shuffle(options)
        payload.append(
            {
                "id": word.id,
                "english": word.english,
                "bengali": answer,
                "meaning": word.other_meaning_for(lang),
                "options": options,
            }
        )
    return payload


@login_required
def rush_setup(request):
    profile = get_profile(request.user)
    return render(
        request,
        "vocabulary/rush_setup.html",
        {
            "categories": PackCategory.choices,
            "best": profile.total_rush_best,
            "word_total": Word.objects.count(),
            "due_total": UserWordSRS.objects.filter(
                user=request.user, next_review_at__lte=timezone.now()
            ).count(),
        },
    )


@login_required
def rush_play(request):
    scope = request.GET.get("scope") or "all"
    words = _session_words(request.user, scope, size=60)
    lang = get_profile(request.user).meaning_language
    pool = _meaning_pool(lang)
    return render(
        request,
        "vocabulary/rush_play.html",
        {
            "scope": scope,
            "questions_json": json.dumps(
                _build_mcq_payload(words, pool, lang), ensure_ascii=False
            ),
            "best": get_profile(request.user).total_rush_best,
        },
    )


@login_required
@require_POST
def rush_finish(request):
    """Record a finished Word Rush: SRS, XP, streak and personal best."""
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "bad payload"}, status=400)

    answers = payload.get("answers") or []
    score = int(payload.get("score") or 0)

    correct_count = wrong_count = 0
    for answer in answers[:200]:
        word = Word.objects.filter(pk=answer.get("id")).first()
        if not word:
            continue
        is_correct = bool(answer.get("correct"))
        srs, _ = UserWordSRS.objects.get_or_create(user=request.user, word=word)
        update_srs(srs, is_correct=is_correct, response_time_sec=answer.get("ms", 0) / 1000)
        srs.save()
        if is_correct:
            correct_count += 1
        else:
            wrong_count += 1

    if correct_count:
        record_activity(request.user, correct=True, count=correct_count)
    if wrong_count:
        record_activity(request.user, correct=False, count=wrong_count)

    profile = get_profile(request.user)
    is_best = score > profile.total_rush_best
    if is_best:
        profile.total_rush_best = score
        profile.save(update_fields=["total_rush_best"])
    award_xp(request.user, score * XP_RUSH_PER_POINT, XPSource.RUSH)

    goal_hit = check_daily_goal(request.user)
    new_badges = sync_achievements(request.user)

    return JsonResponse(
        {
            "score": score,
            "best": profile.total_rush_best,
            "is_best": is_best,
            "xp_earned": score * XP_RUSH_PER_POINT,
            "goal_hit": goal_hit,
            "badges": [{"icon": b.icon, "title": b.title} for b in new_badges],
        }
    )


@login_required
def dictation(request):
    """Memrise/IELTS-style listening drill: hear the word, spell it."""
    scope = request.GET.get("scope") or "all"
    words = _session_words(request.user, scope, size=15)
    lang = get_profile(request.user).meaning_language
    payload = [
        {
            "id": w.id,
            "english": w.english,
            "bengali": w.meaning_for(lang),
            "meaning": w.other_meaning_for(lang),
            "example": (w.example_sentences or [""])[0],
        }
        for w in words
    ]
    return render(
        request,
        "vocabulary/dictation.html",
        {
            "scope": scope,
            "categories": PackCategory.choices,
            "questions_json": json.dumps(payload, ensure_ascii=False),
        },
    )


@login_required
def match_game(request):
    """Quizlet-style Match: pair six words with six meanings against the clock."""
    scope = request.GET.get("scope") or "all"
    words = _session_words(request.user, scope, size=6)
    lang = get_profile(request.user).meaning_language
    payload = [
        {"id": w.id, "english": w.english, "bengali": w.meaning_for(lang)} for w in words
    ]
    return render(
        request,
        "vocabulary/match_game.html",
        {"scope": scope, "pairs_json": json.dumps(payload, ensure_ascii=False)},
    )


@login_required
def learn_mode(request):
    """Quizlet Learn: recognise first, then produce, then you're done."""
    scope = request.GET.get("scope") or "all"
    words = _session_words(request.user, scope, size=12)
    lang = get_profile(request.user).meaning_language
    pool = _meaning_pool(lang, limit=160)

    stages = dict(
        UserWordSRS.objects.filter(user=request.user, word__in=words).values_list(
            "word_id", "learn_stage"
        )
    )
    payload = _build_mcq_payload(words, pool, lang)
    for item in payload:
        item["stage"] = stages.get(item["id"], "recognise")

    return render(
        request,
        "vocabulary/learn_mode.html",
        {
            "scope": scope,
            "categories": PackCategory.choices,
            "questions_json": json.dumps(payload, ensure_ascii=False),
        },
    )


@login_required
@require_POST
def session_finish(request):
    """Shared result sink for Dictation, Match and Learn Mode."""
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "bad payload"}, status=400)

    correct_count = wrong_count = 0
    for answer in (payload.get("answers") or [])[:200]:
        word = Word.objects.filter(pk=answer.get("id")).first()
        if not word:
            continue
        is_correct = bool(answer.get("correct"))
        srs, _ = UserWordSRS.objects.get_or_create(user=request.user, word=word)
        update_srs(srs, is_correct=is_correct)
        srs.save()
        if is_correct:
            correct_count += 1
        else:
            wrong_count += 1

    if correct_count:
        record_activity(request.user, correct=True, count=correct_count)
    if wrong_count:
        record_activity(request.user, correct=False, count=wrong_count)

    xp = correct_count * XP_CORRECT + wrong_count * XP_WRONG
    award_xp(request.user, xp, XPSource.SESSION)
    goal_hit = check_daily_goal(request.user)
    new_badges = sync_achievements(request.user)

    return JsonResponse(
        {
            "correct": correct_count,
            "wrong": wrong_count,
            "xp_earned": xp,
            "goal_hit": goal_hit,
            "badges": [{"icon": b.icon, "title": b.title} for b in new_badges],
        }
    )


# ------------------------------------------------------------ roots explorer


@login_required
def roots(request):
    return render(request, "vocabulary/roots.html", {"families": root_families()})


# ---------------------------------------------------------------- mnemonics


@login_required
@require_POST
def add_mnemonic(request, word_id):
    word = _visible_word_or_404(request, word_id)
    text = (request.POST.get("text") or "").strip()[:400]
    if text:
        Mnemonic.objects.create(word=word, author=request.user, text=text)
        sync_achievements(request.user)

    return render(
        request,
        "vocabulary/partials/mnemonic_list.html",
        _mnemonic_context(request.user, word),
    )


@login_required
@require_POST
def vote_mnemonic(request, mnemonic_id):
    mnemonic = get_object_or_404(Mnemonic.objects.select_related("word"), pk=mnemonic_id)
    if not mnemonic.word.is_public and mnemonic.word.owner_id != request.user.id:
        raise Http404("No such word")
    _, created = MnemonicVote.objects.get_or_create(mnemonic=mnemonic, user=request.user)
    if created:
        Mnemonic.objects.filter(pk=mnemonic.pk).update(votes=F("votes") + 1)

    return render(
        request,
        "vocabulary/partials/mnemonic_list.html",
        _mnemonic_context(request.user, mnemonic.word),
    )


def _mnemonic_context(user, word) -> dict:
    voted = set(
        MnemonicVote.objects.filter(
            user=user, mnemonic__word=word
        ).values_list("mnemonic_id", flat=True)
    )
    mnemonics = list(
        Mnemonic.objects.filter(word=word)
        .filter(Q(is_public=True) | Q(author=user))
        .select_related("author")
    )
    for mnemonic in mnemonics:
        mnemonic.has_voted = mnemonic.id in voted
    return {"word": word, "mnemonics": mnemonics}


# -------------------------------------------------------------- custom decks


@login_required
def deck_list(request):
    decks = (
        CustomDeck.objects.filter(owner=request.user)
        .annotate(
            n_cards=Count("cards"),
            n_due=Count("cards", filter=Q(cards__next_review_at__lte=timezone.now())),
        )
        .order_by("-created_at")
    )
    return render(request, "vocabulary/deck_list.html", {"decks": decks})


@login_required
@require_POST
def deck_create(request):
    title = (request.POST.get("title") or "").strip()[:120]
    if not title:
        messages.error(request, "Give your deck a name first.")
        return redirect("vocabulary:deck_list")

    deck = CustomDeck.objects.create(
        owner=request.user,
        title=title,
        description=(request.POST.get("description") or "").strip()[:500],
    )
    return redirect("vocabulary:deck_detail", deck_id=deck.id)


@login_required
def deck_detail(request, deck_id):
    deck = get_object_or_404(CustomDeck, pk=deck_id, owner=request.user)
    return render(
        request,
        "vocabulary/deck_detail.html",
        {
            "deck": deck,
            "cards": deck.cards.all(),
            "due": deck.cards.filter(next_review_at__lte=timezone.now()).count(),
        },
    )


@login_required
@require_POST
def card_create(request, deck_id):
    deck = get_object_or_404(CustomDeck, pk=deck_id, owner=request.user)
    front = (request.POST.get("front") or "").strip()[:200]
    back = (request.POST.get("back") or "").strip()[:600]
    if front and back:
        CustomCard.objects.create(
            deck=deck,
            front=front,
            back=back,
            hint=(request.POST.get("hint") or "").strip()[:200],
        )
    return redirect("vocabulary:deck_detail", deck_id=deck.id)


@login_required
@require_POST
def card_delete(request, card_id):
    card = get_object_or_404(CustomCard.objects.select_related("deck"), pk=card_id, deck__owner=request.user)
    deck_id = card.deck_id
    card.delete()
    return redirect("vocabulary:deck_detail", deck_id=deck_id)


@login_required
def deck_study(request, deck_id):
    deck = get_object_or_404(CustomDeck, pk=deck_id, owner=request.user)
    cards = list(deck.cards.filter(next_review_at__lte=timezone.now())[:30])
    if not cards:
        cards = list(deck.cards.all()[:30])
    return render(
        request,
        "vocabulary/deck_study.html",
        {
            "deck": deck,
            "cards_json": json.dumps(
                [{"id": c.id, "front": c.front, "back": c.back, "hint": c.hint} for c in cards],
                ensure_ascii=False,
            ),
            "total": len(cards),
        },
    )


@login_required
@require_POST
def card_rate(request, card_id):
    card = get_object_or_404(
        CustomCard.objects.select_related("deck"), pk=card_id, deck__owner=request.user
    )
    update_custom_card(card, request.POST.get("rating", ""))
    record_activity(request.user, correct=request.POST.get("rating") != "again")
    award_xp(request.user, XP_CORRECT, XPSource.CARD)
    return JsonResponse({"ok": True, "next_days": card.interval_days})


# ---------------------------------------------------------------- trophies


@login_required
def achievements(request):
    sync_achievements(request.user)
    profile = get_profile(request.user)
    return render(
        request,
        "vocabulary/achievements.html",
        {
            "board": achievement_board(request.user),
            "profile": profile,
            "level": profile.level_progress,
            "goal": goal_progress(request.user),
        },
    )


@login_required
def leaderboard(request):
    """Ranked XP boards over the day, week, month, year and all time."""
    period = normalise_period(request.GET.get("period"))
    return render(
        request,
        "vocabulary/leaderboard.html",
        {
            "board": leaderboard_board(period, request.user),
            "tabs": leaderboard_tabs(period, request.user),
            "profile": get_profile(request.user),
        },
    )


@login_required
@require_POST
def toggle_meaning_language(request):
    """Flip English→Bangla / English→English from the quick dashboard switch."""
    profile = get_profile(request.user)
    profile.meaning_language = (
        MeaningLanguage.ENGLISH
        if profile.meaning_language == MeaningLanguage.BENGALI
        else MeaningLanguage.BENGALI
    )
    profile.save(update_fields=["meaning_language"])

    next_url = request.POST.get("next") or ""
    if not next_url.startswith("/"):
        next_url = reverse("vocabulary:dashboard")
    return redirect(next_url)


@login_required
@require_POST
def set_daily_goal(request):
    profile = get_profile(request.user)
    try:
        goal = int(request.POST.get("daily_goal", 20))
    except (TypeError, ValueError):
        goal = 20
    profile.daily_goal = max(5, min(goal, 200))
    profile.save(update_fields=["daily_goal"])
    messages.success(request, f"Daily goal set to {profile.daily_goal} reviews.")
    return redirect("vocabulary:achievements")


# ------------------------------------------------------------------- export


# ------------------------------------------------- personalised AI examples


def _interests_key(interests: str) -> str:
    """Normalise interests so cache entries are shared across equivalent input."""
    parts = sorted(p.strip().lower() for p in (interests or "").split(",") if p.strip())
    return ", ".join(parts)[:120] or "general"


@login_required
@require_POST
def generate_examples(request, word_id):
    word = _visible_word_or_404(request, word_id)
    profile = get_profile(request.user)

    interests = (request.POST.get("interests") or profile.interests or "").strip()[:300]
    if interests and interests != profile.interests:
        profile.interests = interests
        profile.save(update_fields=["interests"])

    key = _interests_key(interests)
    cached = GeneratedExample.objects.filter(word=word, interests_key=key).first()
    if cached and request.POST.get("refresh") != "1":
        payload = {"sentences": cached.sentences, "hook": cached.hook, "source": cached.source}
    else:
        payload = personalised_examples(word, interests, profile.meaning_language)
        GeneratedExample.objects.update_or_create(
            word=word,
            interests_key=key,
            defaults={
                "sentences": payload["sentences"],
                "hook": payload["hook"],
                "source": payload["source"],
            },
        )

    return render(
        request,
        "vocabulary/partials/generated_examples.html",
        {"word": word, "generated": payload, "interests": interests},
    )


# --------------------------------------------------------------- debate arena


@login_required
def debate_home(request):
    return render(
        request,
        "vocabulary/debate_home.html",
        {
            "topics": DEBATE_TOPICS,
            "ai_live": ai_is_available(),
            "recent": DebateSession.objects.filter(user=request.user)[:5],
        },
    )


@login_required
def debate_start(request):
    try:
        index = int(request.GET.get("topic", -1))
    except (TypeError, ValueError):
        index = -1
    topic, stance = DEBATE_TOPICS[index] if 0 <= index < len(DEBATE_TOPICS) else random.choice(DEBATE_TOPICS)

    words = _session_words(request.user, request.GET.get("scope") or "all", size=3)
    session = DebateSession.objects.create(user=request.user, topic=topic, stance=stance)
    session.target_words.set(words)

    return render(
        request,
        "vocabulary/debate_room.html",
        {
            "session": session,
            "words": words,
            "ai_live": ai_is_available(),
        },
    )


@login_required
@require_POST
def debate_reply(request, session_id):
    session = get_object_or_404(DebateSession, pk=session_id, user=request.user)
    message = (request.POST.get("message") or "").strip()[:2000]
    if not message:
        return JsonResponse({"error": "empty"}, status=400)

    words = list(session.target_words.all())
    history = list(session.transcript or [])

    result = debate_turn(session.topic, session.stance, words, message, history)

    history.append({"role": "user", "text": message})
    history.append({"role": "opponent", "text": result["reply"]})

    landed = sum(1 for entry in result["word_results"] if entry.get("correct"))
    session.transcript = history[-24:]
    session.turns += 1
    session.words_landed = max(session.words_landed, landed)
    session.best_score = max(session.best_score, int(result.get("score") or 0))
    session.save(update_fields=["transcript", "turns", "words_landed", "best_score"])

    # Landing a word correctly in live argument is the strongest evidence of
    # real production, so grade it into the SRS as a confident success.
    by_name = {w.english.lower(): w for w in words}
    for entry in result["word_results"]:
        word = by_name.get((entry.get("word") or "").lower())
        if not word:
            continue
        srs, _ = UserWordSRS.objects.get_or_create(user=request.user, word=word)
        update_srs(srs, is_correct=bool(entry.get("correct")), quality=5 if entry.get("correct") else 2)
        srs.save()

    record_activity(request.user, correct=landed > 0, count=max(landed, 1))
    award_xp(request.user, landed * XP_CORRECT, XPSource.DICTATION)
    check_daily_goal(request.user)
    sync_achievements(request.user)

    return render(
        request,
        "vocabulary/partials/debate_turn.html",
        {"session": session, "result": result, "message": message, "words": words},
    )


# ------------------------------------------------------------- ambient reader


@login_required
def reader(request):
    return render(
        request,
        "vocabulary/reader.html",
        {"recent": ReadingSession.objects.filter(user=request.user)[:5]},
    )


@login_required
@require_POST
def reader_transform(request):
    text = (request.POST.get("text") or "").strip()
    try:
        rate = float(request.POST.get("rate", 0.05))
    except (TypeError, ValueError):
        rate = 0.05
    rate = max(0.01, min(rate, 0.25))

    lang = get_profile(request.user).meaning_language
    result = ambient_transform(text, rate=rate, lang=lang)

    if result["swap_count"]:
        session = ReadingSession.objects.create(
            user=request.user,
            title=(request.POST.get("title") or "").strip()[:200],
            source_text=text[:20000],
            swap_rate=rate,
            word_count=result["word_count"],
            swap_count=result["swap_count"],
        )
        session.swapped_words.set([s["id"] for s in result["swaps"]])

    return render(
        request,
        "vocabulary/partials/reader_result.html",
        {"result": result, "rate": rate},
    )


# -------------------------------------------------------- etymology constellation


@login_required
def constellation(request):
    lang = get_profile(request.user).meaning_language
    families = root_families(limit_per_root=10)
    nodes: list[dict] = []
    links: list[dict] = []
    seen: set[int] = set()

    for family_index, family in enumerate(families[:26]):
        root_id = f"r{family_index}"
        nodes.append(
            {
                "id": root_id,
                "label": family["root"],
                "type": "root",
                "meaning": family["meaning"],
                "gloss": family["gloss"],
                "size": min(6 + family["total"], 22),
            }
        )
        for word in family["words"]:
            node_id = f"w{word['id']}"
            if word["id"] not in seen:
                seen.add(word["id"])
                nodes.append(
                    {
                        "id": node_id,
                        "label": word["english"],
                        "type": "word",
                        "meaning": (
                            word["english_meaning"] if lang == MeaningLanguage.ENGLISH else word["bengali_meaning"]
                        )
                        or word["bengali_meaning"],
                        "url": f"/words/{word['id']}/",
                        "size": 4,
                    }
                )
            links.append({"source": root_id, "target": node_id})

    return render(
        request,
        "vocabulary/constellation.html",
        {"graph_json": json.dumps({"nodes": nodes, "links": links}, ensure_ascii=False)},
    )


# ---------------------------------------------------------- confusable pairs


@login_required
def confusables(request):
    lang = get_profile(request.user).meaning_language
    return render(
        request,
        "vocabulary/confusables.html",
        {
            "pairs": find_confusable_pairs()[:40],
            "quiz_json": json.dumps(confusable_quiz(limit=12, lang=lang), ensure_ascii=False),
        },
    )


# -------------------------------------------------------------- picture vocab


@login_required
def picture_vocab(request):
    """Match a photo to the hardest (GRE/IELTS) words — a picture-first drill."""
    lang = get_profile(request.user).meaning_language
    return render(
        request,
        "vocabulary/picture_vocab.html",
        {
            "available": pictures.is_available(),
            "cards_json": json.dumps(pictures.build_session(request.user, lang), ensure_ascii=False),
        },
    )


# ------------------------------------------------------- forecast & readiness


@login_required
def flashback(request):
    """Look back at any day you studied — what you saw, and how it went."""
    today = timezone.localdate()
    yesterday = today - timedelta(days=1)
    days = active_days(request.user)
    requested = parse_date(request.GET.get("d") or "")
    if requested and requested > today:
        requested = None

    if requested:
        day = requested
    elif days:
        # Yesterday if it was a study day, otherwise the latest one that was.
        day = yesterday if yesterday in days else days[0]
    else:
        day = yesterday

    # Step between study days rather than blank calendar days.
    older = next((d for d in days if d < day), None)
    newer = next((d for d in reversed(days) if d > day), None)

    return render(
        request,
        "vocabulary/flashback.html",
        {
            "recap": day_recap(request.user, day, limit=None),
            "days": days[:14],
            "older": older,
            "newer": newer,
            "today": today,
            "yesterday": yesterday,
            "streak": current_streak(request.user),
        },
    )


@login_required
def forecast(request):
    profile = get_profile(request.user)
    return render(
        request,
        "vocabulary/forecast.html",
        {
            "profile": profile,
            "curve": forecast_curve(request.user),
            "readiness": readiness(request.user, profile.exam_date),
            "at_risk": at_risk_words(request.user),
        },
    )


@login_required
@require_POST
def set_exam_date(request):
    profile = get_profile(request.user)
    raw = (request.POST.get("exam_date") or "").strip()
    profile.exam_name = (request.POST.get("exam_name") or "").strip()[:40]

    if raw:
        parsed = parse_date(raw)
        if not parsed:
            messages.error(request, "That date did not parse. Use the date picker.")
            return redirect("vocabulary:forecast")
        profile.exam_date = parsed
    else:
        profile.exam_date = None

    profile.save(update_fields=["exam_date", "exam_name"])
    messages.success(
        request,
        f"Exam date set to {profile.exam_date:%d %b %Y}." if profile.exam_date else "Exam date cleared.",
    )
    return redirect("vocabulary:forecast")


@login_required
@require_POST
def set_interests(request):
    profile = get_profile(request.user)
    profile.interests = (request.POST.get("interests") or "").strip()[:300]
    profile.save(update_fields=["interests"])
    messages.success(request, "Interests saved — examples will be tailored to them.")
    return redirect(request.POST.get("next") or "vocabulary:achievements")


@login_required
def export_words(request):
    """CSV that imports cleanly into Anki (front, back, extras)."""
    scope = request.GET.get("scope") or "bookmarks"

    if scope == "all":
        words = (
            Word.objects.filter(is_public=True)
            .select_related("pack")
            .order_by("pack__category", "english")
        )
        stem = "vocabpractice-all"
    elif scope == "weak":
        words = Word.objects.filter(
            id__in=leech_words(request.user, limit=500).values_list("word_id", flat=True)
        ).select_related("pack")
        stem = "vocabpractice-weak"
    else:
        words = Word.objects.filter(bookmarks__user=request.user).select_related("pack")
        stem = "vocabpractice-bookmarks"

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{stem}.csv"'
    response.write("﻿")  # BOM so Excel opens the Bengali correctly

    writer = csv.writer(response)
    writer.writerow(
        ["Word", "Bengali", "English meaning", "Part of speech", "Synonyms", "Antonyms", "Example", "Pack"]
    )
    for word in words:
        writer.writerow(
            [
                word.english,
                word.bengali_meaning,
                word.english_meaning,
                word.get_part_of_speech_display(),
                ", ".join(word.synonyms or []),
                ", ".join(word.antonyms or []),
                (word.example_sentences or [""])[0],
                word.pack.title,
            ]
        )
    return response

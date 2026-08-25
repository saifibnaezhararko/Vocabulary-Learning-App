from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.vocabulary.models import (
    Bookmark,
    PackCategory,
    PartOfSpeech,
    SRSStatus,
    UserWordSRS,
    Word,
    WordPack,
)
from apps.vocabulary.services.activity import (
    current_streak,
    heatmap,
    overall_stats,
    recent_days,
    word_of_the_day,
)
from apps.vocabulary.services.srs import apply_rating, dashboard_buckets, get_due_words
from apps.vocabulary.services.unlock import get_pack_list_with_status, is_pack_unlocked

LOCKED_MESSAGE = "Complete the previous pack with at least 60% to unlock this pack."


def home(request):
    if request.user.is_authenticated:
        return redirect("vocabulary:dashboard")
    return render(
        request,
        "vocabulary/home.html",
        {
            "word_total": Word.objects.count(),
            "pack_total": WordPack.objects.filter(is_active=True).count(),
            "sample_words": Word.objects.order_by("?")[:6],
        },
    )


@login_required
def dashboard(request):
    buckets = dashboard_buckets(request.user)
    stats = overall_stats(request.user)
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
            "next_pack": _next_pack_for(request.user),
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
    return render(
        request,
        "vocabulary/stats.html",
        {
            "stats": overall_stats(request.user),
            "days": recent_days(request.user, days=30),
            "heatmap": heatmap(request.user),
            "packs": get_pack_list_with_status(request.user),
            "sessions": request.user.quiz_sessions.select_related("pack").filter(
                completed_at__isnull=False
            )[:10],
        },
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
        return HttpResponseForbidden(LOCKED_MESSAGE)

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

    words = Word.objects.select_related("pack")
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
    word = get_object_or_404(Word.objects.select_related("pack"), pk=word_id)
    if not is_pack_unlocked(request.user, word.pack):
        return HttpResponseForbidden(LOCKED_MESSAGE)

    word.is_bookmarked = Bookmark.objects.filter(user=request.user, word=word).exists()
    return render(
        request,
        "vocabulary/word_detail.html",
        {
            "word": word,
            "srs": UserWordSRS.objects.filter(user=request.user, word=word).first(),
            "related": Word.objects.filter(pack=word.pack).exclude(pk=word.pk).order_by("?")[:6],
        },
    )


@login_required
def flashcard(request, word_id):
    word = get_object_or_404(Word.objects.select_related("pack"), pk=word_id)
    if not is_pack_unlocked(request.user, word.pack):
        return HttpResponseForbidden(LOCKED_MESSAGE)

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
    word = get_object_or_404(Word.objects.select_related("pack"), pk=word_id)
    if not is_pack_unlocked(request.user, word.pack):
        return HttpResponseForbidden(LOCKED_MESSAGE)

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
    word = get_object_or_404(Word, pk=word_id)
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

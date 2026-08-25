from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.vocabulary.models import Bookmark, PackCategory, Word, WordPack
from apps.vocabulary.services.srs import dashboard_buckets, get_due_words
from apps.vocabulary.services.unlock import get_pack_list_with_status, is_pack_unlocked


def home(request):
    if request.user.is_authenticated:
        return redirect("vocabulary:dashboard")
    return render(request, "vocabulary/home.html")


@login_required
def dashboard(request):
    buckets = dashboard_buckets(request.user)
    due_words = get_due_words(request.user, limit=10)
    bookmarks = Bookmark.objects.filter(user=request.user).select_related("word")[:10]
    return render(
        request,
        "vocabulary/dashboard.html",
        {
            "buckets": buckets,
            "due_words": due_words,
            "bookmarks": bookmarks,
        },
    )


@login_required
def pack_list(request):
    category = request.GET.get("category")
    packs = get_pack_list_with_status(request.user, category=category)
    return render(
        request,
        "vocabulary/pack_list.html",
        {
            "packs": packs,
            "categories": PackCategory.choices,
            "selected_category": category,
        },
    )


@login_required
def pack_detail(request, slug):
    pack = get_object_or_404(WordPack, slug=slug, is_active=True)
    if not is_pack_unlocked(request.user, pack):
        return HttpResponseForbidden("Complete the previous pack with at least 60% to unlock this pack.")

    words = pack.words.all()
    bookmarked_ids = set(
        Bookmark.objects.filter(user=request.user, word__in=words).values_list("word_id", flat=True)
    )
    return render(
        request,
        "vocabulary/pack_detail.html",
        {
            "pack": pack,
            "words": words,
            "bookmarked_ids": bookmarked_ids,
        },
    )


@login_required
def flashcard(request, word_id):
    word = get_object_or_404(Word, pk=word_id)
    if not is_pack_unlocked(request.user, word.pack):
        return HttpResponseForbidden("This pack is locked.")

    show_back = request.GET.get("flip") == "1"
    return render(
        request,
        "vocabulary/partials/flashcard.html",
        {"word": word, "show_back": show_back},
    )


@login_required
def review_due(request):
    due_words = get_due_words(request.user, limit=30)
    return render(request, "vocabulary/review_due.html", {"due_words": due_words})


@login_required
@require_POST
def toggle_bookmark(request, word_id):
    word = get_object_or_404(Word, pk=word_id)
    bookmark, created = Bookmark.objects.get_or_create(user=request.user, word=word)
    if not created:
        bookmark.delete()
        bookmarked = False
    else:
        bookmarked = True

    if request.htmx:
        return render(
            request,
            "vocabulary/partials/bookmark_button.html",
            {"word": word, "bookmarked": bookmarked},
        )
    return redirect("vocabulary:pack_detail", slug=word.pack.slug)

from django.db import transaction
from django.shortcuts import render
from django.utils import timezone

from apps.vocabulary.models import UserPackProgress, WordPack


def locked_response(request, pack, word=None):
    """A styled 'this pack is locked' page instead of a bare 403 body.

    The dictionary deliberately searches the whole bank, so hitting a locked
    word is a normal thing to do — it should explain the route forward rather
    than dump plain text.
    """
    previous = (
        WordPack.objects.filter(
            category=pack.category, order=pack.order - 1, is_active=True
        ).first()
        if pack.order > 1
        else None
    )
    return render(
        request,
        "vocabulary/locked.html",
        {"pack": pack, "word": word, "previous": previous},
        status=403,
    )


def get_or_create_progress(user, pack: WordPack) -> UserPackProgress:
    progress, _ = UserPackProgress.objects.get_or_create(
        user=user,
        pack=pack,
        defaults={"is_unlocked": pack.order == 1},
    )
    return progress


def is_pack_unlocked(user, pack: WordPack) -> bool:
    if pack.order == 1:
        return True

    progress = get_or_create_progress(user, pack)
    if progress.is_unlocked:
        return True

    prev_pack = WordPack.objects.filter(
        category=pack.category,
        order=pack.order - 1,
        is_active=True,
    ).first()
    if not prev_pack:
        return True

    prev_progress = get_or_create_progress(user, prev_pack)
    return prev_progress.is_passed


def get_pack_list_with_status(user, category: str | None = None):
    packs = WordPack.objects.filter(is_active=True)
    if category:
        packs = packs.filter(category=category)

    result = []
    for pack in packs.select_related().prefetch_related("words"):
        unlocked = is_pack_unlocked(user, pack) if user.is_authenticated else pack.order == 1
        progress = None
        if user.is_authenticated:
            progress = get_or_create_progress(user, pack)
            if pack.order == 1 and not progress.is_unlocked:
                progress.is_unlocked = True
                progress.save(update_fields=["is_unlocked"])

        result.append({"pack": pack, "unlocked": unlocked, "progress": progress})
    return result


@transaction.atomic
def record_quiz_attempt(user, pack: WordPack, score_percent: int) -> dict:
    progress = get_or_create_progress(user, pack)
    progress.attempts += 1
    progress.last_attempt_at = timezone.now()
    progress.best_score = max(progress.best_score, score_percent)

    passed = score_percent >= pack.unlock_threshold
    if passed and not progress.completed_at:
        progress.completed_at = timezone.now()

    progress.save()

    next_pack = WordPack.objects.filter(
        category=pack.category,
        order=pack.order + 1,
        is_active=True,
    ).first()

    unlocked_next = False
    if passed and next_pack:
        next_progress, _ = UserPackProgress.objects.get_or_create(
            user=user,
            pack=next_pack,
            defaults={"is_unlocked": True},
        )
        if not next_progress.is_unlocked:
            next_progress.is_unlocked = True
            next_progress.save(update_fields=["is_unlocked"])
        unlocked_next = True

    return {
        "passed": passed,
        "best_score": progress.best_score,
        "unlocked_next_pack": unlocked_next,
        "next_pack_slug": next_pack.slug if unlocked_next and next_pack else None,
    }

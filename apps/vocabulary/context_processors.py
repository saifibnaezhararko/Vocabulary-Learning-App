"""Small bits of state the app shell needs on every authenticated page."""

from django.utils import timezone

from apps.vocabulary.models import MeaningLanguage, StudyDay, UserProfile, UserWordSRS


def nav_state(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {"meaning_lang": MeaningLanguage.BENGALI}

    today = timezone.localdate()
    today_row = StudyDay.objects.filter(user=user, date=today).first()
    profile = UserProfile.objects.filter(user=user).only("meaning_language").first()

    return {
        "due_count": UserWordSRS.objects.filter(
            user=user, next_review_at__lte=timezone.now()
        ).count(),
        "nav_streak": _streak(user, today),
        "today_reviews": today_row.reviews if today_row else 0,
        "meaning_lang": profile.meaning_language if profile else MeaningLanguage.BENGALI,
    }


def _streak(user, today) -> int:
    """Consecutive active days ending today (or yesterday if today is idle)."""
    from datetime import timedelta

    active = set(
        StudyDay.objects.filter(user=user, reviews__gt=0).values_list("date", flat=True)
    )
    if not active:
        return 0

    cursor = today if today in active else today - timedelta(days=1)
    streak = 0
    while cursor in active:
        streak += 1
        cursor -= timedelta(days=1)
    return streak

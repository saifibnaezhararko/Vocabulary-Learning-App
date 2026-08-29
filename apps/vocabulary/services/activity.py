"""Daily activity: streaks, heatmap, word of the day and headline stats."""

from datetime import date, timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.vocabulary.models import SRSStatus, StudyDay, UserWordSRS, Word

HEATMAP_WEEKS = 14
# Upper bound of each intensity bucket; anything above lands in the top level.
HEATMAP_THRESHOLDS = (0, 4, 14, 29)


def record_activity(user, correct: bool | None = None, count: int = 1) -> StudyDay:
    """Log ``count`` reviews for today, tracking how many were correct."""
    today = timezone.localdate()
    day, _ = StudyDay.objects.get_or_create(user=user, date=today)
    day.reviews += count
    if correct:
        day.correct += count
    day.save(update_fields=["reviews", "correct"])
    return day


def _active_dates(user) -> set[date]:
    return set(
        StudyDay.objects.filter(user=user, reviews__gt=0).values_list("date", flat=True)
    )


def current_streak(user) -> int:
    """Consecutive active days ending today (or yesterday, if today is idle)."""
    active = _active_dates(user)
    if not active:
        return 0

    today = timezone.localdate()
    cursor = today if today in active else today - timedelta(days=1)
    streak = 0
    while cursor in active:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def longest_streak(user) -> int:
    active = sorted(_active_dates(user))
    if not active:
        return 0

    best = run = 1
    for prev, cur in zip(active, active[1:]):
        run = run + 1 if cur - prev == timedelta(days=1) else 1
        best = max(best, run)
    return best


def _level(count: int) -> int:
    for level, ceiling in enumerate(HEATMAP_THRESHOLDS):
        if count <= ceiling:
            return level
    return len(HEATMAP_THRESHOLDS)


def heatmap(user, weeks: int = HEATMAP_WEEKS) -> list[list[dict]]:
    """Columns of 7 days (Sunday first), oldest week first — GitHub style."""
    today = timezone.localdate()
    start = today - timedelta(days=weeks * 7 - 1)
    # Snap back to the Sunday that starts that week.
    start -= timedelta(days=(start.weekday() + 1) % 7)

    counts = dict(
        StudyDay.objects.filter(user=user, date__gte=start).values_list("date", "reviews")
    )

    columns: list[list[dict]] = []
    cursor = start
    while cursor <= today:
        week = []
        for _ in range(7):
            count = counts.get(cursor, 0)
            week.append(
                {
                    "date": cursor,
                    "count": count,
                    "level": _level(count) if count else 0,
                    "future": cursor > today,
                }
            )
            cursor += timedelta(days=1)
        columns.append(week)
    return columns


def word_of_the_day(user=None) -> Word | None:
    """Same word for everyone on a given day; rotates deterministically."""
    ids = list(Word.objects.values_list("id", flat=True))
    if not ids:
        return None
    index = timezone.localdate().toordinal() % len(ids)
    return Word.objects.filter(pk=ids[index]).select_related("pack").first()


def day_recap(user, day: date, limit: int | None = 8) -> dict:
    """A flashback for one calendar day: what was reviewed, and how it went.

    Keyed off ``last_reviewed_at`` rather than a dedicated review log — a word
    reviewed again since would have moved on already, which is fine: this is
    a recap of that day's *last* standing, not a full history.
    """
    study_day = StudyDay.objects.filter(user=user, date=day).first()
    reviewed = (
        UserWordSRS.objects.filter(user=user, last_reviewed_at__date=day)
        .select_related("word", "word__pack")
        .order_by("-last_reviewed_at")
    )
    words = list(reviewed[:limit] if limit else reviewed)
    return {
        "date": day,
        "reviews": study_day.reviews if study_day else 0,
        "correct": study_day.correct if study_day else 0,
        "accuracy": study_day.accuracy if study_day else 0,
        "words": words,
        "word_count": reviewed.count(),
    }


def yesterday_recap(user) -> dict:
    """The dashboard flashback card: yesterday, capped at eight words."""
    return day_recap(user, timezone.localdate() - timedelta(days=1))


def active_days(user, limit: int = 60) -> list[date]:
    """Most recent days the learner actually reviewed something, newest first."""
    return list(
        StudyDay.objects.filter(user=user, reviews__gt=0)
        .order_by("-date")
        .values_list("date", flat=True)[:limit]
    )


def overall_stats(user) -> dict:
    srs = UserWordSRS.objects.filter(user=user)
    totals = srs.aggregate(
        tracked=Count("id"),
        reviews=Sum("total_reviews"),
        correct=Sum("total_correct"),
        mastered=Count("id", filter=Q(status=SRSStatus.MASTERED)),
        review=Count("id", filter=Q(status=SRSStatus.REVIEW)),
        learning=Count("id", filter=Q(status=SRSStatus.LEARNING)),
        new=Count("id", filter=Q(status=SRSStatus.NEW)),
    )
    reviews = totals["reviews"] or 0
    correct = totals["correct"] or 0
    total_words = Word.objects.count()
    tracked = totals["tracked"] or 0
    mastered = totals["mastered"] or 0

    return {
        "total_words": total_words,
        "tracked": tracked,
        "untouched": max(total_words - tracked, 0),
        "mastered": mastered,
        "review": totals["review"] or 0,
        "learning": totals["learning"] or 0,
        "new": totals["new"] or 0,
        "reviews": reviews,
        "correct": correct,
        "accuracy": round(100 * correct / reviews) if reviews else 0,
        "mastery_percent": round(100 * mastered / total_words) if total_words else 0,
        "coverage_percent": round(100 * tracked / total_words) if total_words else 0,
        "current_streak": current_streak(user),
        "longest_streak": longest_streak(user),
    }


def recent_days(user, days: int = 30) -> list[dict]:
    """Per-day review counts for the last ``days`` days, oldest first."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    rows = {
        d: (r, c)
        for d, r, c in StudyDay.objects.filter(user=user, date__gte=start).values_list(
            "date", "reviews", "correct"
        )
    }
    out = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        reviews, correct = rows.get(day, (0, 0))
        out.append({"date": day, "reviews": reviews, "correct": correct})
    return out

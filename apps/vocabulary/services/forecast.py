"""Forgetting-curve forecast and exam-readiness maths.

Every other screen in the app is retrospective — what you have done. This one
is predictive: given your current SM-2 state and your exam date, how many words
will you actually still know on the day, and what daily rate closes the gap?

Retention follows Ebbinghaus: R = e^(-t/S), where S (stability) is proportional
to the card's current interval. A word with a 30-day interval is far more
durable than one sitting at 1 day, even though both count as "learned" in a
flat progress bar.
"""

from __future__ import annotations

import math
from datetime import timedelta

from django.utils import timezone

from apps.vocabulary.models import SRSStatus, StudyDay, UserWordSRS, Word

# Retention at which a word is treated as "still known" on exam day.
RECALL_THRESHOLD = 0.80
HORIZON_DAYS = 90


def _stability(interval_days: int, ease: float) -> float:
    """Convert an SM-2 interval into a memory-stability constant."""
    # An interval is chosen so recall sits near 90% at review time, which puts
    # stability at roughly interval / -ln(0.9).
    return max(float(interval_days), 0.5) / 0.105 * (ease / 2.5)


def retention_on(days_ahead: int, interval_days: int, ease: float, days_since: float) -> float:
    stability = _stability(interval_days, ease)
    elapsed = days_since + days_ahead
    return math.exp(-elapsed / stability) if stability > 0 else 0.0


def forecast_curve(user, horizon: int = HORIZON_DAYS, step: int = 5) -> list[dict]:
    """Projected known-word count if the learner stops reviewing today."""
    now = timezone.now()
    records = list(
        UserWordSRS.objects.filter(user=user).values(
            "interval_days", "ease_factor", "last_reviewed_at"
        )
    )
    if not records:
        return []

    prepared = []
    for record in records:
        last = record["last_reviewed_at"]
        days_since = max((now - last).total_seconds() / 86400, 0) if last else 0.0
        prepared.append((record["interval_days"], record["ease_factor"], days_since))

    points = []
    for day in range(0, horizon + 1, step):
        known = sum(
            1
            for interval, ease, days_since in prepared
            if retention_on(day, interval, ease, days_since) >= RECALL_THRESHOLD
        )
        points.append(
            {
                "day": day,
                "known": known,
                "percent": round(100 * known / len(prepared)) if prepared else 0,
            }
        )
    return points


def readiness(user, exam_date=None, target: int | None = None) -> dict:
    """What the exam-day picture looks like, and the rate needed to fix it."""
    today = timezone.localdate()
    total_words = Word.objects.count()
    tracked = UserWordSRS.objects.filter(user=user).count()
    mastered = UserWordSRS.objects.filter(user=user, status=SRSStatus.MASTERED).count()

    # Recent pace: average daily reviews over the last fortnight.
    fortnight_ago = today - timedelta(days=13)
    recent = StudyDay.objects.filter(user=user, date__gte=fortnight_ago)
    recent_reviews = sum(row.reviews for row in recent)
    pace = recent_reviews / 14 if recent_reviews else 0.0

    result = {
        "total_words": total_words,
        "tracked": tracked,
        "mastered": mastered,
        "untouched": max(total_words - tracked, 0),
        "pace": round(pace, 1),
        "exam_date": exam_date,
        "target": target or total_words,
        "has_exam": bool(exam_date),
    }

    if not exam_date:
        return result

    days_left = (exam_date - today).days
    result["days_left"] = days_left

    if days_left <= 0:
        result["verdict"] = "past"
        return result

    curve = forecast_curve(user, horizon=min(days_left, 365), step=max(days_left // 12, 1))
    projected = curve[-1]["known"] if curve else 0
    result["projected_known"] = projected

    goal = target or total_words
    gap = max(goal - projected, 0)
    result["gap"] = gap
    # Each word needs roughly three successful reviews to reach a durable interval.
    result["required_daily"] = math.ceil(gap * 3 / days_left) if days_left else 0
    result["on_track"] = pace >= result["required_daily"]

    if gap == 0:
        result["verdict"] = "ready"
    elif result["on_track"]:
        result["verdict"] = "on_track"
    elif pace > 0:
        result["verdict"] = "behind"
    else:
        result["verdict"] = "idle"

    return result


def at_risk_words(user, days_ahead: int = 14, limit: int = 20):
    """Words that will have decayed below the recall threshold by then."""
    now = timezone.now()
    records = (
        UserWordSRS.objects.filter(user=user, total_reviews__gt=0)
        .select_related("word")
        .order_by("next_review_at")[:400]
    )

    risky = []
    for record in records:
        last = record.last_reviewed_at
        days_since = max((now - last).total_seconds() / 86400, 0) if last else 0.0
        retention = retention_on(days_ahead, record.interval_days, record.ease_factor, days_since)
        if retention < RECALL_THRESHOLD:
            risky.append({"srs": record, "retention": round(100 * retention)})

    risky.sort(key=lambda item: item["retention"])
    return risky[:limit]

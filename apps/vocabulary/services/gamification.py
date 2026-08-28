"""XP, levels, daily goals and achievement badges.

The SRS decides *what* you see; this module decides how it feels — which is
the whole reason Duolingo-style apps retain people who bounce off raw Anki.
"""

from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.vocabulary.models import (
    Achievement,
    Bookmark,
    Mnemonic,
    SRSStatus,
    StudyDay,
    UserAchievement,
    UserProfile,
    UserWordSRS,
    XPEvent,
    XPSource,
)

# XP awarded per event. Deliberately small so levels stay meaningful.
XP_CORRECT = 10
XP_WRONG = 2          # you still learn from a miss
XP_QUIZ_PASS = 40
XP_GOAL_MET = 50
XP_RUSH_PER_POINT = 1

ACHIEVEMENT_SEED = [
    ("first-steps", "First Steps", "Review your first word", "🌱", "bronze", "reviews", 1, 1),
    ("century", "Century", "Complete 100 reviews", "💯", "silver", "reviews", 100, 2),
    ("grinder", "The Grinder", "Complete 1,000 reviews", "⚙️", "gold", "reviews", 1000, 3),
    ("week-warrior", "Week Warrior", "Keep a 7-day streak", "🔥", "bronze", "streak", 7, 4),
    ("fortnight", "Unbroken", "Keep a 30-day streak", "🗓️", "gold", "streak", 30, 5),
    ("first-mastery", "Locked In", "Master your first word", "🔒", "bronze", "mastered", 1, 6),
    ("fifty-mastered", "Vocabulary Builder", "Master 50 words", "📚", "silver", "mastered", 50, 7),
    ("five-hundred", "Word Hoard", "Master 500 words", "🏛️", "platinum", "mastered", 500, 8),
    ("sharpshooter", "Sharpshooter", "Reach 90% lifetime accuracy over 50+ reviews", "🎯", "gold", "accuracy", 90, 9),
    ("collector", "Collector", "Bookmark 25 words", "⭐", "bronze", "bookmarks", 25, 10),
    ("mnemonist", "Mnemonist", "Write 5 memory hooks", "🧠", "silver", "mnemonics", 5, 11),
    ("speed-demon", "Speed Demon", "Score 40+ in a single Word Rush", "⚡", "gold", "rush_best", 40, 12),
]


def get_profile(user) -> UserProfile:
    profile, _ = UserProfile.objects.get_or_create(user=user)
    return profile


def award_xp(user, amount: int, source: str = XPSource.OTHER) -> UserProfile:
    """Add XP to the running total *and* record it in the ledger.

    Every award must come through here — a direct ``profile.xp +=`` leaves the
    total right but the periodic leaderboards blind to it.
    """
    profile = get_profile(user)
    if amount:
        profile.xp += amount
        profile.save(update_fields=["xp"])
        XPEvent.objects.create(user=user, amount=amount, source=source)
    return profile


def goal_progress(user) -> dict:
    """Today's reviews against the user's daily goal."""
    profile = get_profile(user)
    today = timezone.localdate()
    row = StudyDay.objects.filter(user=user, date=today).first()
    done = row.reviews if row else 0
    goal = profile.daily_goal or 1

    return {
        "done": done,
        "goal": goal,
        "percent": min(round(100 * done / goal), 100),
        "met": done >= goal,
        "remaining": max(goal - done, 0),
    }


def check_daily_goal(user) -> bool:
    """Award the once-a-day goal bonus. Returns True the moment it's hit."""
    profile = get_profile(user)
    today = timezone.localdate()
    if profile.last_goal_met_on == today:
        return False

    if goal_progress(user)["met"]:
        profile.last_goal_met_on = today
        profile.save(update_fields=["last_goal_met_on"])
        award_xp(user, XP_GOAL_MET, XPSource.GOAL)
        return True
    return False


def _metrics(user) -> dict:
    srs = UserWordSRS.objects.filter(user=user)
    totals = srs.aggregate(
        reviews=Sum("total_reviews"),
        correct=Sum("total_correct"),
        mastered=Count("id", filter=Q(status=SRSStatus.MASTERED)),
    )
    reviews = totals["reviews"] or 0
    correct = totals["correct"] or 0
    profile = get_profile(user)

    from apps.vocabulary.context_processors import _streak

    return {
        "reviews": reviews,
        "mastered": totals["mastered"] or 0,
        # Guard the accuracy badge behind a sample size so 1/1 doesn't unlock it.
        "accuracy": round(100 * correct / reviews) if reviews >= 50 else 0,
        "streak": _streak(user, timezone.localdate()),
        "bookmarks": Bookmark.objects.filter(user=user).count(),
        "mnemonics": Mnemonic.objects.filter(author=user).count(),
        "rush_best": profile.total_rush_best,
    }


def sync_achievements(user) -> list[Achievement]:
    """Grant every badge the user now qualifies for; return the new ones."""
    if not Achievement.objects.exists():
        seed_achievements()

    metrics = _metrics(user)
    already = set(
        UserAchievement.objects.filter(user=user).values_list("achievement_id", flat=True)
    )

    newly = []
    for achievement in Achievement.objects.all():
        if achievement.id in already:
            continue
        if metrics.get(achievement.metric, 0) >= achievement.threshold:
            UserAchievement.objects.get_or_create(user=user, achievement=achievement)
            newly.append(achievement)
    return newly


def achievement_board(user) -> list[dict]:
    """Every badge with its earned state and progress, for the trophy case."""
    if not Achievement.objects.exists():
        seed_achievements()

    metrics = _metrics(user)
    earned = {
        ua.achievement_id: ua.earned_at
        for ua in UserAchievement.objects.filter(user=user)
    }

    board = []
    for achievement in Achievement.objects.all():
        value = metrics.get(achievement.metric, 0)
        board.append(
            {
                "achievement": achievement,
                "earned": achievement.id in earned,
                "earned_at": earned.get(achievement.id),
                "value": value,
                "percent": min(round(100 * value / achievement.threshold), 100)
                if achievement.threshold
                else 0,
            }
        )
    return board


def seed_achievements() -> None:
    for code, title, description, icon, tier, metric, threshold, order in ACHIEVEMENT_SEED:
        Achievement.objects.update_or_create(
            code=code,
            defaults={
                "title": title,
                "description": description,
                "icon": icon,
                "tier": tier,
                "metric": metric,
                "threshold": threshold,
                "order": order,
            },
        )

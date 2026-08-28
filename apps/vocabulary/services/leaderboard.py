"""XP leaderboards over daily / weekly / monthly / yearly windows.

Every board is a sum over :class:`~apps.vocabulary.models.XPEvent` rows inside a
window, so the same code answers "today" and "this year" — only the lower bound
moves. Windows are anchored to the *local* calendar (``TIME_ZONE``), because a
learner's "today" is their day, not UTC's.
"""

import datetime

from django.contrib.auth import get_user_model
from django.db.models import Sum
from django.utils import timezone

from apps.vocabulary.models import UserProfile, XPEvent

# slug -> (tab label, heading, blurb for an empty board)
PERIODS = {
    "daily": ("Today", "Today's XP", "No XP earned yet today — be the first on the board."),
    "weekly": ("This week", "This week's XP", "Nobody has scored this week yet."),
    "monthly": ("This month", "This month's XP", "Nothing on the board for this month yet."),
    "yearly": ("This year", "This year's XP", "Nothing on the board for this year yet."),
    "all": ("All time", "All-time XP", "No XP has been earned yet."),
}
DEFAULT_PERIOD = "weekly"


def normalise_period(value: str | None) -> str:
    return value if value in PERIODS else DEFAULT_PERIOD


def window_start(period: str, now=None) -> datetime.datetime | None:
    """First instant of the window, or None for the unbounded all-time board."""
    now = now or timezone.localtime()
    today = now.date()

    if period == "daily":
        start = today
    elif period == "weekly":
        start = today - datetime.timedelta(days=today.weekday())  # Monday
    elif period == "monthly":
        start = today.replace(day=1)
    elif period == "yearly":
        start = today.replace(month=1, day=1)
    else:
        return None

    midnight = datetime.datetime.combine(start, datetime.time.min)
    return timezone.make_aware(midnight, timezone.get_current_timezone())


def window_label(period: str, now=None) -> str:
    """Human description of the window a board covers."""
    now = now or timezone.localtime()
    if period == "daily":
        return now.strftime("%A, %d %B %Y")
    if period == "weekly":
        start = timezone.localtime(window_start(period, now)).date()
        end = start + datetime.timedelta(days=6)
        return f"Week of {start.strftime('%d %b')} — {end.strftime('%d %b')}"
    if period == "monthly":
        return now.strftime("%B %Y")
    if period == "yearly":
        return now.strftime("%Y")
    return "Since the beginning"


def _totals(period: str, now=None):
    """[(user_id, xp)] for the window, best first, zero/negative totals dropped."""
    events = XPEvent.objects.all()
    start = window_start(period, now)
    if start is not None:
        events = events.filter(created_at__gte=start)

    rows = (
        events.values("user_id")
        .annotate(xp=Sum("amount"))
        .filter(xp__gt=0)
        .order_by("-xp", "user_id")
    )
    return [(row["user_id"], row["xp"]) for row in rows]


def _rank_map(totals) -> dict[int, int]:
    """Competition ranking — equal scores share a rank, the next one skips."""
    ranks, previous_xp, previous_rank = {}, None, 0
    for index, (user_id, xp) in enumerate(totals, start=1):
        if xp == previous_xp:
            ranks[user_id] = previous_rank
        else:
            ranks[user_id] = previous_rank = index
            previous_xp = xp
    return ranks


def _decorate(totals, ranks, user_ids, current_user_id=None) -> list[dict]:
    """Turn (user_id, xp) pairs into rows carrying name, avatar and level."""
    profiles = {
        profile.user_id: profile
        for profile in UserProfile.objects.filter(user_id__in=user_ids).select_related("user")
    }
    # A user can earn XP before a profile row exists; fall back to the username.
    names = dict(
        get_user_model().objects.filter(id__in=user_ids).values_list("id", "username")
    )

    by_id = dict(totals)
    rows = []
    for user_id in user_ids:
        profile = profiles.get(user_id)
        rows.append(
            {
                "rank": ranks.get(user_id),
                "user_id": user_id,
                "profile": profile,
                "name": profile.name if profile else names.get(user_id, "Learner"),
                "level": profile.level if profile else 1,
                "xp": by_id.get(user_id, 0),
                "is_me": user_id == current_user_id,
            }
        )
    return rows


def board(period: str, user=None, limit: int = 25) -> dict:
    """Everything the leaderboard page renders, decided here rather than in the template."""
    period = normalise_period(period)
    totals = _totals(period)
    ranks = _rank_map(totals)

    current_id = user.id if user is not None and user.is_authenticated else None
    top_ids = [user_id for user_id, _ in totals[:limit]]
    rows = _decorate(totals, ranks, top_ids, current_id)

    # The viewer's own row is always available, whether or not they made the cut,
    # so the page can show "you: 340 XP, #58" without a second lookup.
    me = None
    if current_id is not None:
        if current_id in ranks:
            me = _decorate(totals, ranks, [current_id], current_id)[0]
        else:
            me = {
                "rank": None,
                "user_id": current_id,
                "profile": UserProfile.objects.filter(user_id=current_id).first(),
                "name": user.get_username(),
                "level": 1,
                "xp": 0,
                "is_me": True,
            }

    # A podium needs three people to stand on it; below that it just looks broken,
    # so the whole board falls back to a plain list.
    use_podium = len(rows) >= 3
    if use_podium:
        first, second, third = rows[0], rows[1], rows[2]
        first["place"], first["medal"] = 1, "🥇"
        second["place"], second["medal"] = 2, "🥈"
        third["place"], third["medal"] = 3, "🥉"
        podium = [second, first, third]  # visual order: silver, gold, bronze
        rest = rows[3:]
    else:
        podium, rest = [], rows

    label, heading, empty = PERIODS[period]
    return {
        "period": period,
        "label": label,
        "heading": heading,
        "empty_message": empty,
        "window": window_label(period),
        "rows": rows,
        "me": me,
        "me_in_top": bool(me and me["user_id"] in set(top_ids)),
        "use_podium": use_podium,
        "podium": podium,
        "rest": rest,
        "total_players": len(totals),
    }


def tabs(active: str, user=None) -> list[dict]:
    """The period switcher, each tab carrying the viewer's own XP for that window."""
    active = normalise_period(active)
    mine = my_xp_by_period(user)
    return [
        {"slug": slug, "label": label, "active": slug == active, "my_xp": mine.get(slug, 0)}
        for slug, (label, _, _) in PERIODS.items()
    ]


def my_xp_by_period(user) -> dict[str, int]:
    """This user's own XP in each window — for the profile/dashboard strip."""
    if user is None or not user.is_authenticated:
        return {slug: 0 for slug in PERIODS}

    result = {}
    for slug in PERIODS:
        events = XPEvent.objects.filter(user=user)
        start = window_start(slug)
        if start is not None:
            events = events.filter(created_at__gte=start)
        result[slug] = events.aggregate(total=Sum("amount"))["total"] or 0
    return result

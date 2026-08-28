import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.vocabulary.models import StudyDay, XPEvent, XPSource
from apps.vocabulary.services.gamification import (
    XP_GOAL_MET,
    award_xp,
    check_daily_goal,
    get_profile,
)
from apps.vocabulary.services.leaderboard import board, window_start


def make_user(name):
    return get_user_model().objects.create_user(name, password="pw-for-tests-1")


def backdate(event, days=0, hours=0):
    """Move an XP event into the past — the ledger stamps 'now' on create."""
    event.created_at = timezone.now() - datetime.timedelta(days=days, hours=hours)
    event.save(update_fields=["created_at"])
    return event


class AwardXPTests(TestCase):
    def setUp(self):
        self.user = make_user("asha")

    def test_award_writes_ledger_and_total(self):
        award_xp(self.user, 30, XPSource.REVIEW)
        self.assertEqual(get_profile(self.user).xp, 30)
        event = XPEvent.objects.get(user=self.user)
        self.assertEqual(event.amount, 30)
        self.assertEqual(event.source, XPSource.REVIEW)

    def test_zero_award_records_nothing(self):
        award_xp(self.user, 0)
        self.assertEqual(XPEvent.objects.count(), 0)

    def test_daily_goal_bonus_reaches_the_ledger(self):
        """Regression: the bonus used to bump profile.xp without a ledger row."""
        profile = get_profile(self.user)
        StudyDay.objects.create(user=self.user, date=timezone.localdate(), reviews=profile.daily_goal)

        self.assertTrue(check_daily_goal(self.user))

        event = XPEvent.objects.get(user=self.user, source=XPSource.GOAL)
        self.assertEqual(event.amount, XP_GOAL_MET)
        self.assertEqual(get_profile(self.user).xp, XP_GOAL_MET)

    def test_daily_goal_bonus_is_once_a_day(self):
        profile = get_profile(self.user)
        StudyDay.objects.create(user=self.user, date=timezone.localdate(), reviews=profile.daily_goal)
        check_daily_goal(self.user)
        self.assertFalse(check_daily_goal(self.user))
        self.assertEqual(XPEvent.objects.filter(source=XPSource.GOAL).count(), 1)


class WindowTests(TestCase):
    def test_windows_start_at_local_midnight(self):
        for period in ("daily", "weekly", "monthly", "yearly"):
            start = window_start(period)
            local = timezone.localtime(start)
            self.assertEqual((local.hour, local.minute, local.second), (0, 0, 0), period)

    def test_all_time_is_unbounded(self):
        self.assertIsNone(window_start("all"))

    def test_weekly_starts_on_monday(self):
        self.assertEqual(timezone.localtime(window_start("weekly")).weekday(), 0)


class BoardTests(TestCase):
    def setUp(self):
        self.a = make_user("asha")
        self.b = make_user("bijoy")

    def test_older_xp_drops_out_of_the_daily_window(self):
        backdate(XPEvent.objects.create(user=self.a, amount=100), days=3)
        award_xp(self.b, 10)

        daily = board("daily")
        self.assertEqual([r["name"] for r in daily["rows"]], ["bijoy"])

        all_time = board("all")
        self.assertEqual([r["name"] for r in all_time["rows"]], ["asha", "bijoy"])

    def test_yearly_excludes_last_year(self):
        backdate(XPEvent.objects.create(user=self.a, amount=500), days=400)
        self.assertEqual(board("yearly")["rows"], [])
        self.assertEqual(board("all")["total_players"], 1)

    def test_ranking_is_ordered_and_ties_share_a_rank(self):
        c = make_user("chaya")
        award_xp(self.a, 50)
        award_xp(self.b, 50)
        award_xp(c, 10)

        rows = board("all")["rows"]
        self.assertEqual([r["xp"] for r in rows], [50, 50, 10])
        # Competition ranking: two firsts, then third.
        self.assertEqual([r["rank"] for r in rows], [1, 1, 3])

    def test_users_with_no_xp_are_absent(self):
        award_xp(self.a, 10)
        self.assertEqual(board("all")["total_players"], 1)

    def test_viewer_row_is_returned_even_when_off_the_top(self):
        award_xp(self.a, 5)
        for index in range(30):
            award_xp(make_user(f"rival{index}"), 100 + index)

        data = board("all", user=self.a, limit=25)
        self.assertFalse(data["me_in_top"])
        self.assertEqual(data["me"]["name"], "asha")
        self.assertEqual(data["me"]["xp"], 5)
        self.assertEqual(data["me"]["rank"], 31)
        self.assertEqual(len(data["rows"]), 25)

    def test_viewer_with_no_xp_gets_a_placeholder_row(self):
        award_xp(self.b, 10)
        data = board("all", user=self.a)
        self.assertIsNone(data["me"]["rank"])
        self.assertEqual(data["me"]["xp"], 0)

    def test_podium_only_forms_with_three_players(self):
        award_xp(self.a, 30)
        award_xp(self.b, 20)
        two = board("all")
        self.assertFalse(two["use_podium"])
        self.assertEqual(len(two["rest"]), 2)

        award_xp(make_user("chaya"), 10)
        three = board("all")
        self.assertTrue(three["use_podium"])
        # Displayed silver, gold, bronze so the winner stands in the middle.
        self.assertEqual([r["place"] for r in three["podium"]], [2, 1, 3])
        self.assertEqual(three["rest"], [])

    def test_display_name_is_used_when_set(self):
        profile = get_profile(self.a)
        profile.display_name = "Asha R."
        profile.save(update_fields=["display_name"])
        award_xp(self.a, 10)
        self.assertEqual(board("all")["rows"][0]["name"], "Asha R.")


class LeaderboardViewTests(TestCase):
    def setUp(self):
        self.user = make_user("asha")
        self.url = reverse("vocabulary:leaderboard")

    def test_requires_login(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_renders_every_period(self):
        self.client.force_login(self.user)
        award_xp(self.user, 40)
        for period in ("daily", "weekly", "monthly", "yearly", "all"):
            response = self.client.get(self.url, {"period": period})
            self.assertEqual(response.status_code, 200, period)
            self.assertContains(response, "Leaderboard")

    def test_unknown_period_falls_back(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"period": "fortnightly"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["board"]["period"], "weekly")

    def test_empty_board_renders(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"period": "daily"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No XP earned yet today")

    def test_dashboard_shows_the_weekly_card(self):
        self.client.force_login(self.user)
        award_xp(self.user, 25)
        response = self.client.get(reverse("vocabulary:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Leaderboard — this week")

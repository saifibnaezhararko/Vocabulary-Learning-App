import datetime
import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.vocabulary.models import (
    PackCategory,
    PartOfSpeech,
    StudyDay,
    UserWordSRS,
    Word,
    WordImage,
    WordPack,
    XPEvent,
    XPSource,
)
from apps.vocabulary.services.flashcards import (
    MASTERY_BOX,
    REGRADE_COOLDOWN,
    deck_board,
    grade_card,
    reset_deck,
    resolve_deck,
    session_cards,
)
from apps.vocabulary.services.gamification import (
    XP_GOAL_MET,
    award_xp,
    check_daily_goal,
    get_profile,
)
from apps.vocabulary.services.leaderboard import board, window_start
from apps.vocabulary.services.pictures import HINT_CHARS, _caption_from_slug, _hint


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


class FlashcardDeckTests(TestCase):
    """The Magoosh-style ladder: five knows to master, a miss back to level 1."""

    def setUp(self):
        self.user = make_user("card-learner")
        self.pack = WordPack.objects.create(
            title="Deck A", slug="deck-a", category=PackCategory.BASIC, order=1
        )
        self.words = [
            Word.objects.create(
                pack=self.pack,
                english=f"word{i}",
                bengali_meaning=f"অর্থ{i}",
                part_of_speech=PartOfSpeech.NOUN,
                order_in_pack=i,
            )
            for i in range(1, 6)
        ]

    def cool_off(self, word):
        """Push the last review outside the re-grade window."""
        srs = UserWordSRS.objects.get(user=self.user, word=word)
        srs.last_reviewed_at = timezone.now() - REGRADE_COOLDOWN - datetime.timedelta(seconds=5)
        srs.save(update_fields=["last_reviewed_at"])

    def test_five_knows_master_a_card(self):
        word = self.words[0]
        for expected in range(1, MASTERY_BOX + 1):
            result = grade_card(self.user, word, knew=True)
            self.assertEqual(result["box"], expected)
            self.cool_off(word)

        self.assertTrue(result["mastered"])
        self.assertTrue(result["just_mastered"])
        self.assertEqual(result["label"], "Mastered")

        # Already at the top: another know cannot push it past five.
        self.assertEqual(grade_card(self.user, word, knew=True)["box"], MASTERY_BOX)

    def test_a_miss_drops_the_card_to_level_one(self):
        word = self.words[0]
        for _ in range(3):
            grade_card(self.user, word, knew=True)
            self.cool_off(word)
        self.assertEqual(UserWordSRS.objects.get(user=self.user, word=word).box, 3)

        self.assertEqual(grade_card(self.user, word, knew=False)["box"], 1)

    def test_repeat_inside_the_round_moves_the_box_but_not_the_schedule(self):
        word = self.words[0]
        grade_card(self.user, word, knew=True)
        before = UserWordSRS.objects.get(user=self.user, word=word)

        result = grade_card(self.user, word, knew=False)

        after = UserWordSRS.objects.get(user=self.user, word=word)
        self.assertEqual(result["box"], 1, "the repeat must still move the card")
        self.assertFalse(result["counted"])
        self.assertEqual(result["xp"], 0, "a repeat must not farm XP")
        self.assertEqual(after.total_reviews, before.total_reviews)
        self.assertEqual(after.next_review_at, before.next_review_at)

    def test_deck_board_splits_mastered_learning_and_unseen(self):
        UserWordSRS.objects.create(user=self.user, word=self.words[0], box=MASTERY_BOX)
        UserWordSRS.objects.create(user=self.user, word=self.words[1], box=2)
        # A row with box 0 is a word the flashcard mode has never shown.
        UserWordSRS.objects.create(user=self.user, word=self.words[2], box=0)

        stats = next(
            d["stats"] for d in deck_board(self.user) if d["pack"] == self.pack
        )
        self.assertEqual(
            (stats["total"], stats["mastered"], stats["learning"], stats["unseen"]),
            (5, 1, 1, 3),
        )
        self.assertEqual(stats["percent"], 20)

    def test_session_serves_the_least_known_cards_first(self):
        UserWordSRS.objects.create(user=self.user, word=self.words[0], box=4)
        UserWordSRS.objects.create(user=self.user, word=self.words[1], box=1)

        cards, revising = self.session(size=5)
        self.assertFalse(revising)
        # Lowest box first — never-seen cards, then level 1, then level 4 —
        # and deck order breaks ties inside a box.
        self.assertEqual(
            [c.english for c in cards],
            ["word3", "word4", "word5", "word2", "word1"],
        )

    def test_a_finished_deck_falls_back_to_revision(self):
        for word in self.words:
            UserWordSRS.objects.create(user=self.user, word=word, box=MASTERY_BOX)

        cards, revising = self.session(size=3)
        self.assertTrue(revising)
        self.assertEqual(len(cards), 3)

    def session(self, size):
        deck = resolve_deck(self.user, self.pack.slug, None)
        return session_cards(self.user, deck["words"], size)

    def test_an_unknown_deck_is_not_silently_swapped_for_words(self):
        self.assertIsNone(resolve_deck(self.user, "no-such-pack", None))
        self.assertIsNone(resolve_deck(self.user, None, "no-such-set"))

    def test_study_and_grade_round_trip(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("vocabulary:flashcard_study"), {"deck": self.pack.slug}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["card_count"], 5)

        response = self.client.post(
            reverse("vocabulary:flashcard_grade"),
            data=json.dumps({"word_id": self.words[0].id, "knew": True}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["box"], 1)
        self.assertTrue(XPEvent.objects.filter(user=self.user).exists())

    def test_reset_clears_the_boxes_but_keeps_the_history(self):
        grade_card(self.user, self.words[0], knew=True)
        reset_deck(self.user, self.words)

        srs = UserWordSRS.objects.get(user=self.user, word=self.words[0])
        self.assertEqual(srs.box, 0)
        self.assertEqual(srs.total_reviews, 1, "resetting a deck must not erase reviews")


class PictureHintTests(TestCase):
    """The caption line shown under a Picture Vocab photo."""

    def setUp(self):
        pack = WordPack.objects.create(
            title="GRE", slug="gre-hints", category=PackCategory.GRE
        )
        self.word = Word.objects.create(
            pack=pack, english="candid", part_of_speech=PartOfSpeech.ADJ
        )

    def hint(self, caption, english=None):
        if english:
            self.word.english = english
        return _hint(
            WordImage(word=self.word, photo_url="https://x/y.jpg", caption=caption)
        )

    def test_caption_is_sentence_cased_and_tidied(self):
        self.assertEqual(
            self.hint("  a man   shielding  his eyes "), "A man shielding his eyes"
        )

    def test_no_caption_means_no_hint(self):
        self.assertEqual(self.hint(""), "")

    def test_the_answer_word_is_masked_out(self):
        hint = self.hint("A candid portrait of two friends")
        self.assertNotIn("candid", hint.lower())
        self.assertIn("portrait of two friends", hint)

    def test_inflections_of_the_answer_are_masked_too(self):
        self.assertNotIn("candidly", self.hint("Two friends candidly talking").lower())

    def test_a_word_merely_containing_the_answer_survives(self):
        self.assertIn("beekeeper", self.hint("A beekeeper at work", english="eke"))

    def test_a_long_caption_is_cut_at_a_word_boundary(self):
        hint = self.hint("word " * 60)
        self.assertLessEqual(len(hint), HINT_CHARS + 1)
        self.assertTrue(hint.endswith("word…"), hint)

    def test_a_caption_can_be_read_back_out_of_a_pexels_url(self):
        self.assertEqual(
            _caption_from_slug("https://www.pexels.com/photo/dramatic-mountain-peak-36070381/"),
            "dramatic mountain peak",
        )

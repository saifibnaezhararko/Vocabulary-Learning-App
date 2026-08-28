from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.feedback.models import Feedback, FeatureRequest, FeatureVote, RequestStatus


class FeatureBoardTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user("asha", password="pw-for-tests-1")
        self.other = User.objects.create_user("ben", password="pw-for-tests-2")
        self.client.force_login(self.user)

    def _post_request(self, **overrides):
        data = {
            "title": "Bookmark-only review",
            "description": "Let me run a review session over just my bookmarked words.",
            "area": "review",
        }
        data.update(overrides)
        return self.client.post(reverse("feedback:feature_create"), data)

    def test_board_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("feedback:feature_list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_create_request_self_votes(self):
        self._post_request()
        feature = FeatureRequest.objects.get()
        self.assertEqual(feature.user, self.user)
        self.assertEqual(feature.vote_count, 1)
        self.assertEqual(feature.status, RequestStatus.OPEN)

    def test_create_request_rejects_blank_title(self):
        response = self._post_request(title="   ")
        self.assertFalse(FeatureRequest.objects.exists())
        self.assertRedirects(response, reverse("feedback:feature_list"))

    def test_unknown_area_falls_back_to_other(self):
        self._post_request(area="not-a-real-area")
        self.assertEqual(FeatureRequest.objects.get().area, "other")

    def test_vote_toggles_and_recounts(self):
        self._post_request()
        feature = FeatureRequest.objects.get()
        url = reverse("feedback:feature_vote", args=[feature.id])

        self.client.force_login(self.other)
        self.client.post(url)
        feature.refresh_from_db()
        self.assertEqual(feature.vote_count, 2)

        self.client.post(url)
        feature.refresh_from_db()
        self.assertEqual(feature.vote_count, 1)
        self.assertFalse(FeatureVote.objects.filter(user=self.other).exists())

    def test_vote_is_idempotent_per_user(self):
        self._post_request()
        feature = FeatureRequest.objects.get()
        # The author already holds a vote, so their POST removes it rather than
        # stacking a second one.
        self.client.post(reverse("feedback:feature_vote", args=[feature.id]))
        feature.refresh_from_db()
        self.assertEqual(feature.vote_count, 0)

    def test_board_marks_users_own_votes(self):
        self._post_request()
        response = self.client.get(reverse("feedback:feature_list"))
        self.assertTrue(response.context["requests"][0].has_voted)

    def test_board_filters_by_status_and_owner(self):
        self._post_request()
        self.client.force_login(self.other)
        self._post_request(title="Dark mode for the reader")

        response = self.client.get(reverse("feedback:feature_list"), {"mine": "1"})
        self.assertEqual(len(response.context["requests"]), 1)
        self.assertEqual(response.context["requests"][0].user, self.other)

        response = self.client.get(reverse("feedback:feature_list"), {"status": "shipped"})
        self.assertEqual(len(response.context["requests"]), 0)

    def test_detail_page_renders(self):
        self._post_request()
        feature = FeatureRequest.objects.get()
        response = self.client.get(reverse("feedback:feature_detail", args=[feature.id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Bookmark-only review")

    def test_author_can_withdraw_open_request(self):
        self._post_request()
        feature = FeatureRequest.objects.get()
        self.client.post(reverse("feedback:feature_delete", args=[feature.id]))
        self.assertFalse(FeatureRequest.objects.exists())

    def test_non_author_cannot_delete(self):
        self._post_request()
        feature = FeatureRequest.objects.get()
        self.client.force_login(self.other)
        response = self.client.post(reverse("feedback:feature_delete", args=[feature.id]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(FeatureRequest.objects.exists())

    def test_planned_request_cannot_be_withdrawn(self):
        self._post_request()
        feature = FeatureRequest.objects.get()
        FeatureRequest.objects.filter(pk=feature.pk).update(status=RequestStatus.PLANNED)
        self.client.post(reverse("feedback:feature_delete", args=[feature.id]))
        self.assertTrue(FeatureRequest.objects.exists())


class FeedbackTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user("asha", password="pw-for-tests-1")
        self.other = User.objects.create_user("ben", password="pw-for-tests-2")
        self.client.force_login(self.user)

    def test_send_feedback(self):
        response = self.client.post(
            reverse("feedback:feedback_create"),
            {"kind": "bug", "rating": "4", "message": "The rush timer keeps running after I finish."},
        )
        self.assertRedirects(response, reverse("feedback:feedback_home"))
        entry = Feedback.objects.get()
        self.assertEqual(entry.user, self.user)
        self.assertEqual(entry.kind, "bug")
        self.assertEqual(entry.rating, 4)

    def test_blank_message_is_rejected(self):
        self.client.post(reverse("feedback:feedback_create"), {"kind": "bug", "message": "  "})
        self.assertFalse(Feedback.objects.exists())

    def test_out_of_range_rating_is_dropped(self):
        self.client.post(
            reverse("feedback:feedback_create"), {"rating": "9", "message": "Nice app"}
        )
        self.assertIsNone(Feedback.objects.get().rating)

    def test_home_lists_only_own_feedback(self):
        Feedback.objects.create(user=self.other, message="Not yours")
        Feedback.objects.create(user=self.user, message="Mine")

        response = self.client.get(reverse("feedback:feedback_home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Mine")
        self.assertNotContains(response, "Not yours")

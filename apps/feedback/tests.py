import shutil
import tempfile
from io import BytesIO

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.feedback.models import Feedback, FeatureRequest, FeatureVote, RequestStatus


def make_image(size=(120, 90), colour="red", name="shot.png"):
    """A real encoded PNG, as an upload."""
    buffer = BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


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


@override_settings(PRIVATE_MEDIA_ROOT=tempfile.mkdtemp(prefix="vocab-shots-"))
class FeedbackScreenshotTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user("asha", password="pw-for-tests-1")
        self.other = User.objects.create_user("ben", password="pw-for-tests-2")
        self.client.force_login(self.user)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(settings.PRIVATE_MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    def _send(self, screenshot=None, **extra):
        data = {"message": "The review timer keeps resetting.", "kind": "bug", **extra}
        if screenshot is not None:
            data["screenshot"] = screenshot
        return self.client.post(reverse("feedback:feedback_create"), data)

    def test_feedback_saves_with_a_screenshot(self):
        response = self._send(make_image())
        self.assertRedirects(response, reverse("feedback:feedback_home"))

        entry = Feedback.objects.get()
        self.assertTrue(entry.screenshot)
        self.assertTrue(entry.screenshot.name.startswith("screenshots/"))

    def test_screenshot_is_kept_out_of_public_media(self):
        self._send(make_image())
        entry = Feedback.objects.get()

        self.assertTrue(entry.screenshot.storage.exists(entry.screenshot.name))
        self.assertFalse((settings.MEDIA_ROOT / entry.screenshot.name).exists())

    def test_screenshot_is_not_required(self):
        self._send()
        self.assertTrue(Feedback.objects.filter(screenshot="").exists())

    def test_a_bad_screenshot_keeps_the_typed_message(self):
        junk = SimpleUploadedFile("nope.png", b"not an image", content_type="image/png")
        # Not assertRedirects: it follows the redirect, and the draft is
        # handed back exactly once.
        response = self._send(junk)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("feedback:feedback_home"))
        self.assertFalse(Feedback.objects.exists())

        page = self.client.get(reverse("feedback:feedback_home"))
        self.assertContains(page, "The review timer keeps resetting.")

        # ...and only once — a reload comes back to an empty form.
        self.assertNotContains(
            self.client.get(reverse("feedback:feedback_home")),
            "The review timer keeps resetting.",
        )

    def test_oversized_screenshot_is_rejected(self):
        too_big = SimpleUploadedFile("huge.png", b"x" * (6 * 1024 * 1024), content_type="image/png")
        self._send(too_big)
        self.assertFalse(Feedback.objects.exists())

    def test_author_can_open_their_screenshot(self):
        self._send(make_image())
        entry = Feedback.objects.get()

        response = self.client.get(
            reverse("feedback:feedback_screenshot", args=[entry.id])
        )
        self.assertEqual(response.status_code, 200)
        # Opaque images come back out of clean_image as JPEG.
        self.assertEqual(response["Content-Type"], "image/jpeg")

    def test_another_user_cannot_open_it(self):
        self._send(make_image())
        entry = Feedback.objects.get()

        self.client.force_login(self.other)
        response = self.client.get(
            reverse("feedback:feedback_screenshot", args=[entry.id])
        )
        self.assertEqual(response.status_code, 404)

    def test_staff_can_open_it(self):
        self._send(make_image())
        entry = Feedback.objects.get()

        self.other.is_staff = True
        self.other.save(update_fields=["is_staff"])
        self.client.force_login(self.other)
        response = self.client.get(
            reverse("feedback:feedback_screenshot", args=[entry.id])
        )
        self.assertEqual(response.status_code, 200)

    def test_anonymous_visitors_are_sent_to_login(self):
        self._send(make_image())
        entry = Feedback.objects.get()

        self.client.logout()
        response = self.client.get(
            reverse("feedback:feedback_screenshot", args=[entry.id])
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_entry_without_a_screenshot_has_nothing_to_serve(self):
        self._send()
        entry = Feedback.objects.get()
        response = self.client.get(
            reverse("feedback:feedback_screenshot", args=[entry.id])
        )
        self.assertEqual(response.status_code, 404)

    def test_thumbnail_appears_in_the_history(self):
        self._send(make_image())
        entry = Feedback.objects.get()

        page = self.client.get(reverse("feedback:feedback_home"))
        self.assertContains(page, reverse("feedback:feedback_screenshot", args=[entry.id]))

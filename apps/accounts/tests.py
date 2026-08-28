import shutil
import tempfile
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.vocabulary.services.gamification import get_profile


def make_image(size=(120, 90), colour="red", fmt="PNG", name=None):
    """A real encoded image, as an upload."""
    buffer = BytesIO()
    Image.new("RGB", size, colour).save(buffer, format=fmt)
    extension = "png" if fmt == "PNG" else "jpg"
    return SimpleUploadedFile(
        name or f"shot.{extension}", buffer.getvalue(), content_type=f"image/{extension}"
    )


class ProfileTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user("asha", password="pw-for-tests-1")
        self.client.force_login(self.user)

    def test_profile_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("accounts:profile"))
        self.assertEqual(response.status_code, 302)

    def test_profile_renders_for_user_without_a_profile_row(self):
        response = self.client.get(reverse("accounts:profile"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "asha")

    def test_edit_saves_user_and_profile_fields(self):
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "display_name": "Asha R.",
                "bio": "Sitting the GRE in December.",
                "avatar_emoji": "🦊",
                "native_language": "Bengali",
                "first_name": "Asha",
                "last_name": "Rahman",
                "email": "asha@example.com",
                "daily_goal": "30",
                "interests": "cardiology, football",
                "exam_name": "GRE",
                "exam_date": "2026-12-01",
            },
        )
        self.assertRedirects(response, reverse("accounts:profile"))

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "asha@example.com")
        self.assertEqual(self.user.get_full_name(), "Asha Rahman")

        profile = get_profile(self.user)
        self.assertEqual(profile.display_name, "Asha R.")
        self.assertEqual(profile.avatar_emoji, "🦊")
        self.assertEqual(profile.native_language, "Bengali")
        self.assertEqual(profile.daily_goal, 30)
        self.assertEqual(str(profile.exam_date), "2026-12-01")

    def test_name_falls_back_to_username(self):
        profile = get_profile(self.user)
        self.assertEqual(profile.name, "asha")
        profile.display_name = "Asha R."
        self.assertEqual(profile.name, "Asha R.")

    def test_daily_goal_is_clamped(self):
        self.client.post(reverse("accounts:profile_edit"), {"daily_goal": "9999"})
        self.assertEqual(get_profile(self.user).daily_goal, 200)

    def test_unlisted_avatar_is_ignored(self):
        self.client.post(reverse("accounts:profile_edit"), {"avatar_emoji": "<script>"})
        self.assertEqual(get_profile(self.user).avatar_emoji, "🦉")

    def test_bad_exam_date_does_not_save(self):
        self.client.post(reverse("accounts:profile_edit"), {"exam_date": "not-a-date"})
        self.assertIsNone(get_profile(self.user).exam_date)

    def test_clearing_exam_date(self):
        self.client.post(reverse("accounts:profile_edit"), {"exam_date": "2026-12-01"})
        self.client.post(reverse("accounts:profile_edit"), {"exam_date": ""})
        self.assertIsNone(get_profile(self.user).exam_date)

    def test_edit_page_renders(self):
        response = self.client.get(reverse("accounts:profile_edit"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Edit profile")

    def test_password_change_page_renders(self):
        response = self.client.get(reverse("accounts:password_change"))
        self.assertEqual(response.status_code, 200)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="vocab-avatars-"))
class AvatarUploadTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user("asha", password="pw-for-tests-1")
        self.client.force_login(self.user)

    @classmethod
    def tearDownClass(cls):
        from django.conf import settings

        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    def _upload(self, upload, **extra):
        data = {"daily_goal": "20", **extra}
        if upload is not None:
            data["avatar_image"] = upload
        return self.client.post(reverse("accounts:profile_edit"), data)

    def test_photo_is_saved_and_shown_on_the_profile(self):
        response = self._upload(make_image())
        self.assertRedirects(response, reverse("accounts:profile"))

        profile = get_profile(self.user)
        self.assertTrue(profile.avatar_image)
        self.assertTrue(profile.avatar_url.startswith("/media/avatars/"))

        page = self.client.get(reverse("accounts:profile"))
        self.assertContains(page, profile.avatar_url)

    def test_photo_is_cropped_square_and_stripped_of_its_filename(self):
        self._upload(make_image(size=(400, 200), name="holiday-photo.png"))
        profile = get_profile(self.user)

        with Image.open(profile.avatar_image) as image:
            self.assertEqual(image.width, image.height)
        self.assertNotIn("holiday-photo", profile.avatar_image.name)

    def test_oversized_photo_is_rejected(self):
        too_big = SimpleUploadedFile("huge.png", b"x" * (6 * 1024 * 1024), content_type="image/png")
        self._upload(too_big)
        self.assertFalse(get_profile(self.user).avatar_image)

    def test_a_file_that_only_claims_to_be_an_image_is_rejected(self):
        fake = SimpleUploadedFile("payload.png", b"<?php echo 1; ?>", content_type="image/png")
        response = self._upload(fake)
        self.assertRedirects(response, reverse("accounts:profile_edit"))
        self.assertFalse(get_profile(self.user).avatar_image)

    def test_a_rejected_photo_leaves_the_existing_one_alone(self):
        self._upload(make_image())
        original = get_profile(self.user).avatar_image.name

        self._upload(SimpleUploadedFile("nope.png", b"not an image", content_type="image/png"))
        profile = get_profile(self.user)
        self.assertEqual(profile.avatar_image.name, original)
        self.assertTrue(profile.avatar_image.storage.exists(original))

    def test_replacing_a_photo_deletes_the_old_file(self):
        self._upload(make_image())
        profile = get_profile(self.user)
        first, storage = profile.avatar_image.name, profile.avatar_image.storage

        self._upload(make_image(colour="blue"))
        profile.refresh_from_db()
        self.assertNotEqual(profile.avatar_image.name, first)
        self.assertFalse(storage.exists(first))

    def test_removing_the_photo_falls_back_to_the_emoji(self):
        self._upload(make_image())
        self._upload(None, remove_avatar_image="1")

        profile = get_profile(self.user)
        self.assertFalse(profile.avatar_image)
        self.assertEqual(profile.avatar_url, "")
        self.assertEqual(profile.avatar_emoji, "🦉")

    def test_a_bad_exam_date_does_not_drop_the_saved_photo(self):
        self._upload(make_image())
        saved = get_profile(self.user).avatar_image.name

        self._upload(None, exam_date="not-a-date")
        profile = get_profile(self.user)
        self.assertEqual(profile.avatar_image.name, saved)
        self.assertTrue(profile.avatar_image.storage.exists(saved))

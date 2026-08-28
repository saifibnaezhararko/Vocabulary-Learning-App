from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.vocabulary.services.gamification import get_profile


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

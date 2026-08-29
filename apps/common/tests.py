"""Tests for the uploads-survive-a-deploy machinery.

The point of ``DatabaseStorage`` and ``bootstrap_data`` is that nothing a
learner creates is ever lost to a redeploy, so these cover the two ways that
promise could quietly break: bytes that do not survive a round trip, and a
deploy step that stamps on live rows.
"""

from io import BytesIO

from django.core.exceptions import SuspiciousFileOperation
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.files.storage import FileSystemStorage
from django.test import RequestFactory, TestCase, override_settings

from apps.common.models import StoredFile
from apps.common.storage import DatabaseStorage, media_storage, private_storage
from apps.common.views import stored_media
from apps.vocabulary.models import Word, WordPack


class DatabaseStorageTests(TestCase):
    def setUp(self):
        self.storage = DatabaseStorage(base_url="/media/")

    def test_saved_bytes_come_back_unchanged(self):
        name = self.storage.save("avatars/owl.png", ContentFile(b"\x89PNG-not-really"))
        with self.storage.open(name) as handle:
            self.assertEqual(handle.read(), b"\x89PNG-not-really")

    def test_file_lands_in_a_row_not_on_disk(self):
        self.storage.save("avatars/owl.png", ContentFile(b"12345"))
        row = StoredFile.objects.get(name="avatars/owl.png")
        self.assertEqual(bytes(row.content), b"12345")
        self.assertEqual(row.size, 5)

    def test_second_save_of_a_name_gets_a_new_one(self):
        first = self.storage.save("avatars/owl.png", ContentFile(b"one"))
        second = self.storage.save("avatars/owl.png", ContentFile(b"two"))
        self.assertNotEqual(first, second)
        with self.storage.open(first) as handle:
            self.assertEqual(handle.read(), b"one")

    def test_exists_and_delete(self):
        self.storage.save("avatars/owl.png", ContentFile(b"x"))
        self.assertTrue(self.storage.exists("avatars/owl.png"))
        self.storage.delete("avatars/owl.png")
        self.assertFalse(self.storage.exists("avatars/owl.png"))
        self.assertFalse(StoredFile.objects.filter(name="avatars/owl.png").exists())

    def test_missing_file_raises_rather_than_returning_empty(self):
        with self.assertRaises(FileNotFoundError):
            self.storage.open("avatars/nobody.png")
        with self.assertRaises(FileNotFoundError):
            self.storage.size("avatars/nobody.png")

    def test_public_url_is_under_media_url(self):
        self.storage.save("avatars/owl.png", ContentFile(b"x"))
        self.assertEqual(self.storage.url("avatars/owl.png"), "/media/avatars/owl.png")

    def test_private_storage_has_no_url_at_all(self):
        """A screenshot must never be reachable by guessing a URL."""
        private = DatabaseStorage()
        private.save("screenshots/2026/08/shot.png", ContentFile(b"x"))
        with self.assertRaises(ValueError):
            private.url("screenshots/2026/08/shot.png")

    @override_settings(DB_BACKED_MEDIA_MAX_BYTES=16)
    def test_oversized_upload_is_refused(self):
        with self.assertRaises(SuspiciousFileOperation):
            self.storage.save("avatars/huge.png", ContentFile(b"x" * 17))

    def test_listdir_splits_directories_from_files(self):
        self.storage.save("word_images/a.jpg", ContentFile(b"a"))
        self.storage.save("word_images/deep/b.jpg", ContentFile(b"b"))
        directories, files = self.storage.listdir("word_images")
        self.assertEqual(directories, ["deep"])
        self.assertEqual(files, ["a.jpg"])


class StorageSelectionTests(TestCase):
    """The disk/database choice is a settings switch, not a code change."""

    @override_settings(DB_BACKED_MEDIA=False)
    def test_disk_by_default(self):
        self.assertIsInstance(media_storage(), FileSystemStorage)
        self.assertIsInstance(private_storage(), FileSystemStorage)

    @override_settings(DB_BACKED_MEDIA=True)
    def test_database_when_switched_on(self):
        self.assertIsInstance(media_storage(), DatabaseStorage)
        self.assertIsInstance(private_storage(), DatabaseStorage)
        # Public gets a URL, private deliberately does not.
        self.assertEqual(media_storage().base_url, "/media/")
        self.assertIsNone(private_storage().base_url)


@override_settings(DB_BACKED_MEDIA=True)
class StoredMediaViewTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_serves_the_stored_bytes(self):
        media_storage().save("avatars/owl.png", ContentFile(b"pretend-png"))
        response = stored_media(self.factory.get("/media/avatars/owl.png"), "avatars/owl.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"pretend-png")
        self.assertEqual(response["Content-Type"], "image/png")

    def test_unknown_file_is_a_404(self):
        from django.http import Http404

        with self.assertRaises(Http404):
            stored_media(self.factory.get("/media/nope.png"), "nope.png")


class BootstrapDataTests(TestCase):
    """The deploy step runs on every deploy, so it must only ever seed once."""

    def test_seeds_an_empty_database(self):
        self.assertFalse(Word.objects.exists())
        call_command("bootstrap_data", verbosity=0)
        self.assertTrue(Word.objects.exists())
        self.assertTrue(WordPack.objects.exists())

    def test_leaves_a_populated_database_alone(self):
        pack = WordPack.objects.create(title="Live pack", slug="live-pack", category="basic")
        word = Word.objects.create(
            pack=pack, english="persist", bengali_meaning="টিকে থাকা", part_of_speech="verb"
        )
        call_command("bootstrap_data", verbosity=0)
        self.assertEqual(Word.objects.count(), 1)
        word.refresh_from_db()
        self.assertEqual(word.english, "persist")

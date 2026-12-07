import tempfile
from io import StringIO
from pathlib import Path

from django.core.files.storage import default_storage
from django.core.management import call_command
from django.test import TestCase, override_settings


class UploadMediaTests(TestCase):
    def test_copies_new_files_and_skips_existing_ones(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "resources" / "audio").mkdir(parents=True)
            (root / "resources" / "audio" / "a.mp3").write_bytes(b"one")
            (root / "b.txt").write_bytes(b"two")
            storages = {
                "default": {"BACKEND": "django.core.files.storage.memory.InMemoryStorage"},
                "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
            }
            with override_settings(MEDIA_ROOT=root, STORAGES=storages):
                call_command("upload_media", stdout=StringIO())
                self.assertTrue(default_storage.exists("resources/audio/a.mp3"))
                self.assertEqual(default_storage.open("b.txt").read(), b"two")
                out = StringIO()
                call_command("upload_media", stdout=out)
                self.assertIn("0 uploaded, 2 already there", out.getvalue())

    def test_dry_run_uploads_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "x.txt").write_bytes(b"x")
            storages = {
                "default": {"BACKEND": "django.core.files.storage.memory.InMemoryStorage"},
                "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
            }
            with override_settings(MEDIA_ROOT=Path(tmp), STORAGES=storages):
                call_command("upload_media", "--dry-run", stdout=StringIO())
                self.assertFalse(default_storage.exists("x.txt"))

"""Copy the files in the local media folder into the configured file storage (the cloud bucket)."""
from django.conf import settings
from django.core.files import File
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Upload everything in the local media folder to the configured storage. Files already there are skipped."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only list what would be uploaded.")

    def handle(self, *args, **options):
        root = settings.MEDIA_ROOT
        if not root.is_dir():
            self.stdout.write("No local media folder, nothing to upload.")
            return
        uploaded = skipped = 0
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            name = path.relative_to(root).as_posix()
            if default_storage.exists(name):
                skipped += 1
                continue
            if options["dry_run"]:
                self.stdout.write(f"Would upload {name}")
            else:
                with path.open("rb") as handle:
                    default_storage.save(name, File(handle))
                self.stdout.write(f"Uploaded {name}")
            uploaded += 1
        self.stdout.write(self.style.SUCCESS(f"{uploaded} uploaded, {skipped} already there."))

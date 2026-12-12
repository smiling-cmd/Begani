from django.core.management.base import BaseCommand, CommandError

from administration import jobs


class Command(BaseCommand):
    help = (
        "Run all of Begani's timed jobs once: pass overdue urgent requests on, expire unanswered booking "
        "requests and unpaid activity holds, resume payouts blocked by setup changes, and purge old Tua chats, counsellor chats "
        "and audit logs. Safe to run every minute (cron: * * * * *)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--only", nargs="+", choices=[name for name, _ in jobs.JOBS], help="Run just these jobs.")

    def handle(self, *args, only=None, **options):
        results = jobs.run_all(only=only)
        failed = []
        for name, result in results.items():
            self.stdout.write(f"{name}: {result}")
            if "error" in result:
                failed.append(name)
        if failed:
            raise CommandError(f"These jobs failed: {', '.join(failed)}")

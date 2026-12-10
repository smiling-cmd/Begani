"""Check that the email settings work: python manage.py send_test_email you@example.com"""
from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Send one test email using the current email settings and report what is wrong if it fails."

    def add_arguments(self, parser):
        parser.add_argument("to", help="Address to send the test message to.")

    def handle(self, *args, **options):
        backend = settings.EMAIL_BACKEND.rsplit(".", 1)[-1]
        self.stdout.write(f"Backend: {backend}, from: {settings.DEFAULT_FROM_EMAIL}")
        if "console" in settings.EMAIL_BACKEND or "locmem" in settings.EMAIL_BACKEND:
            self.stdout.write(self.style.WARNING("This backend prints or stores emails; nothing is delivered. Configure an email backend to deliver messages."))
        elif settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend" and (
            settings.EMAIL_HOST in ("", "localhost")
            or not settings.EMAIL_HOST_USER
            or not settings.EMAIL_HOST_PASSWORD
        ):
            self.stdout.write(self.style.WARNING("One or more SMTP settings (host, username, or password) are empty."))
        try:
            sent = send_mail("Begani test email", "If you can read this, Begani email is working.", settings.DEFAULT_FROM_EMAIL, [options["to"]], fail_silently=False)
        except Exception as exc:
            raise CommandError(f"Could not send: {exc}")
        self.stdout.write(self.style.SUCCESS(f"Sent {sent} message to {options['to']}."))

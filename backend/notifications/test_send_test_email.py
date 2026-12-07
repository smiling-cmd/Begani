from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings


class SendTestEmailTests(TestCase):
    def test_sends_one_message(self):
        out = StringIO()
        call_command("send_test_email", "me@example.com", stdout=out)
        self.assertEqual(mail.outbox[0].to, ["me@example.com"])
        self.assertIn("Sent 1 message", out.getvalue())

    @override_settings(EMAIL_BACKEND="notifications.test_emails.BrokenBackend")
    def test_failure_is_reported(self):
        with self.assertRaises(CommandError):
            call_command("send_test_email", "me@example.com", stdout=StringIO())

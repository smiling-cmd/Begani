from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from accounts.models import User
from administration.management.commands.seed_demo import DEMO_DOMAIN
from bookings.models import Booking, NoShowReport
from payments.models import Payment, Payout, Refund


@override_settings(DEBUG=True)
class SeedDemoTests(TestCase):
    def run_seed(self, *args):
        out = StringIO()
        call_command("seed_demo", *args, stdout=out)
        return out.getvalue()

    def test_builds_data_the_reports_can_use_and_money_adds_up(self):
        self.run_seed()
        self.assertEqual(User.objects.filter(email__endswith=DEMO_DOMAIN, role="student").count(), 14)
        self.assertTrue(User.objects.filter(email=f"demo.admin{DEMO_DOMAIN}", role="admin").exists())
        self.assertGreater(Booking.objects.count(), 30)
        self.assertTrue(NoShowReport.objects.exists())
        for payout in Payout.objects.all():
            self.assertEqual(payout.commission_kes + payout.net_kes, payout.gross_kes)
        for refund in Refund.objects.all():
            self.assertEqual(refund.amount, refund.payment.amount)
        for booking in Booking.objects.filter(status="completed", fee_kes_snapshot__gt=0):
            self.assertEqual(Payment.objects.filter(booking=booking, status="succeeded").count(), 1)

    def test_admin_report_endpoint_shows_the_demo_data(self):
        self.run_seed()
        admin = User.objects.get(email=f"demo.admin{DEMO_DOMAIN}")
        self.client.force_login(admin)
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(admin)
        data = client.get("/api/administration/reports/", {"start": "2020-01-01", "end": "2099-01-01"}).json()
        self.assertGreater(data["bookings"]["total"], 30)
        self.assertGreater(data["payments"]["succeeded_kes"], 0)
        self.assertGreater(data["activities"]["registrations"], 10)

    def test_running_twice_does_not_duplicate_and_reset_rebuilds(self):
        self.run_seed()
        first = Booking.objects.count()
        self.assertIn("already there", self.run_seed())
        self.assertEqual(Booking.objects.count(), first)
        self.run_seed("--reset")
        self.assertEqual(Booking.objects.count(), first)  # same random seed, same data
        self.assertEqual(User.objects.filter(email__endswith=DEMO_DOMAIN, role="student").count(), 14)

    def test_refuses_when_debug_is_off(self):
        with override_settings(DEBUG=False):
            with self.assertRaises(CommandError):
                call_command("seed_demo", stdout=StringIO())

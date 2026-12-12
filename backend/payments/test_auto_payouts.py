from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from bookings.models import Booking
from payments.models import Payment, Payout, TherapistPayoutAccount

from .test_payments import PaymentTestBase


class PayoutLifecycleTests(PaymentTestBase):
    def setUp(self):
        super().setUp()
        self.t_client = APIClient()
        self.t_client.force_authenticate(self.therapist.user)

    def make_past(self, booking):
        Booking.objects.filter(pk=booking.pk).update(starts_at=timezone.now() - timedelta(hours=1))
        booking.refresh_from_db()
        Payment.objects.create(
            booking=booking, amount=booking.fee_kes_snapshot, status=Payment.Status.SUCCEEDED,
            reference=f"paid-{booking.pk}",
        )
        return booking

    @override_settings(DARAJA_B2C_SECURITY_CREDENTIAL="")
    def test_completed_paid_session_records_pending_payout_without_b2c_configuration(self):
        booking = self.make_past(self.booking(Booking.Status.CONFIRMED))
        TherapistPayoutAccount.objects.create(
            therapist=self.therapist, phone="254712345678", account_name="Amina Otieno",
        )
        response = self.t_client.post(
            f"/api/bookings/{booking.id}/status/",
            {"status": "completed"},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        payout = Payout.objects.get(booking=booking)
        self.assertEqual((payout.status, payout.gross_kes, payout.net_kes), (Payout.Status.PENDING, 1000, 900))
        self.assertIn("not configured", payout.failure_reason.lower())

    def test_unpaid_session_does_not_create_payout(self):
        booking = self.make_past(self.booking(Booking.Status.CONFIRMED))
        Payment.objects.filter(booking=booking).delete()
        response = self.t_client.post(
            f"/api/bookings/{booking.id}/status/",
            {"status": "completed"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(Payout.objects.filter(booking=booking).exists())


class PruneBookingsTests(PaymentTestBase):
    def run_cmd(self, *args):
        out = StringIO()
        call_command("prune_bookings", *args, stdout=out)
        return out.getvalue()

    def make_past(self, count):
        made = []
        for days_ago in range(1, count + 1):
            booking = self.booking(Booking.Status.COMPLETED)
            Booking.objects.filter(pk=booking.pk).update(starts_at=timezone.now() - timedelta(days=days_ago))
            Payout.objects.create(booking=booking, gross_kes=1000, commission_rate_percent=10)
            made.append(booking.pk)
        return made

    def test_dry_run_changes_nothing_and_yes_keeps_newest(self):
        ids = self.make_past(5)
        self.assertIn("Dry run", self.run_cmd("--keep", "2"))
        self.assertEqual(Booking.objects.count(), 5)
        self.run_cmd("--keep", "2", "--yes")
        self.assertEqual(set(Booking.objects.values_list("pk", flat=True)), set(ids[:2]))
        self.assertEqual(Payout.objects.count(), 2)

    def test_future_bookings_are_never_deleted(self):
        future = self.booking(Booking.Status.CONFIRMED)
        self.make_past(2)
        self.run_cmd("--keep", "0", "--yes")
        self.assertEqual(list(Booking.objects.values_list("pk", flat=True)), [future.pk])

    @override_settings(DARAJA_ENV="production")
    def test_refuses_with_production_m_pesa_configured(self):
        with self.assertRaises(CommandError):
            self.run_cmd("--yes")

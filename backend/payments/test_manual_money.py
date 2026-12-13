from unittest import mock

from django.utils import timezone
from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import User
from activities.models import Activity, ActivityRegistration
from bookings.models import Booking
from notifications.models import Notification

from . import daraja, services
from .models import LedgerEntry, Payment, Payout, Refund, TherapistPayoutAccount
from .test_payments import PaymentTestBase


class ManualMoneyTests(PaymentTestBase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user(email="adm@example.com", password="x", role=User.Role.ADMIN, is_active=True)
        self.a_client = APIClient()
        self.a_client.force_authenticate(self.admin)

    def paid_refund(self):
        b = self.booking()
        pay = Payment.objects.create(
            reference="ref-1", booking=b, amount=1000, status=Payment.Status.SUCCEEDED,
            phone_masked="0712***678", phone_full="254712345678", mpesa_receipt="QWE123RTY4",
        )
        services.request_refund_if_paid(booking=b, reason="Counsellor cancelled")
        return Refund.objects.get(payment=pay)

    def test_refund_created_notifies_student(self):
        r = self.paid_refund()
        self.assertEqual(r.status, Refund.Status.PENDING)
        self.assertTrue(Notification.objects.filter(user=self.user, type="refund_requested").exists())

    def test_admin_lists_refund_with_phone(self):
        self.paid_refund()
        res = self.a_client.get("/api/payments/admin/refunds/?status=pending")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data[0]["phone"], "254712345678")
        self.assertEqual(res.data[0]["paid_receipt"], "QWE123RTY4")

    def test_admin_sees_received_payment_before_payout_is_payable(self):
        booking = self.booking()
        Payment.objects.create(
            booking=booking, amount=1000, status=Payment.Status.SUCCEEDED,
            paid_at=timezone.now(), mpesa_receipt="QWE123RTY4",
        )
        payout = Payout.objects.create(booking=booking, gross_kes=1000, commission_rate_percent=10)

        received = self.a_client.get("/api/payments/admin/received/")
        self.assertEqual(received.status_code, 200)
        self.assertEqual((received.data[0]["kind"], received.data[0]["student_alias"], received.data[0]["fee_kes"]), ("session", self.student.alias, 1000))
        self.assertEqual(self.a_client.get("/api/payments/admin/payouts/").data, [])

        Booking.objects.filter(pk=booking.pk).update(status=Booking.Status.COMPLETED)
        payouts = self.a_client.get("/api/payments/admin/payouts/").data
        self.assertEqual([row["id"] for row in payouts], [str(payout.pk)])

    def test_admin_can_filter_activity_and_therapist_payments_separately(self):
        booking = self.booking()
        Payment.objects.create(
            booking=booking, amount=1000, status=Payment.Status.SUCCEEDED,
            paid_at=timezone.now(), mpesa_receipt="SESSION123",
        )
        activity = Activity.objects.create(
            title="Campus hike", type=Activity.Type.HIKING, starts_at=timezone.now(),
            location_text="Campus", capacity=10, fee_kes=300,
        )
        registration = ActivityRegistration.objects.create(
            activity=activity, student=self.student, status=ActivityRegistration.Status.REGISTERED,
        )
        Payment.objects.create(
            registration=registration, amount=300, status=Payment.Status.SUCCEEDED,
            paid_at=timezone.now(), mpesa_receipt="ACTIVITY123",
        )

        sessions = self.a_client.get("/api/payments/admin/received/?kind=session")
        activities = self.a_client.get("/api/payments/admin/received/?kind=activity")
        self.assertEqual([row["kind"] for row in sessions.data], ["session"])
        self.assertEqual([row["kind"] for row in activities.data], ["activity"])

    def test_complete_refund_once(self):
        r = self.paid_refund()
        url = f"/api/payments/admin/refunds/{r.pk}/complete/"
        self.assertEqual(self.a_client.post(url, {"mpesa_reference": "bad"}, format="json").status_code, 400)
        ok = self.a_client.post(url, {"mpesa_reference": "sgk1a2b3c4", "note": "sent"}, format="json")
        self.assertEqual(ok.status_code, 200, ok.data)
        r.refresh_from_db()
        self.assertEqual((r.status, r.mpesa_reference, r.handled_by), (Refund.Status.SUCCEEDED, "SGK1A2B3C4", self.admin))
        self.assertEqual(LedgerEntry.objects.filter(type=LedgerEntry.Type.REFUND_OUT).count(), 1)
        self.assertTrue(Notification.objects.filter(user=self.user, type="refund_sent").exists())
        self.assertEqual(self.a_client.post(url, {"mpesa_reference": "SGK1A2B3C4"}, format="json").status_code, 409)
        self.assertEqual(LedgerEntry.objects.filter(type=LedgerEntry.Type.REFUND_OUT).count(), 1)

    def test_non_admin_forbidden(self):
        self.assertEqual(self.client.get("/api/payments/admin/refunds/").status_code, 403)
        self.assertEqual(self.client.get("/api/payments/admin/received/").status_code, 403)
        self.assertEqual(self.client.get("/api/payments/admin/payouts/").status_code, 403)

    def test_payout_mark_paid(self):
        b = self.booking(Booking.Status.COMPLETED)
        p = Payout.objects.create(booking=b, gross_kes=1000, commission_rate_percent=10)
        TherapistPayoutAccount.objects.create(therapist=self.therapist, phone="254712345678", account_name="Amina")
        rows = self.a_client.get("/api/payments/admin/payouts/").data
        self.assertEqual((len(rows), rows[0]["net_kes"], rows[0]["has_account"]), (1, 900, True))
        url = f"/api/payments/admin/payouts/{p.pk}/mark-paid/"
        self.assertEqual(self.a_client.post(url, {"mpesa_reference": ""}, format="json").status_code, 400)
        self.assertEqual(self.a_client.post(url, {"mpesa_reference": "SGK9Z8Y7X6"}, format="json").status_code, 200)
        p.refresh_from_db()
        self.assertEqual(p.status, Payout.Status.PAID)
        self.assertTrue(Notification.objects.filter(user=self.therapist.user, type="payout_sent").exists())
        self.assertEqual(self.a_client.post(url, {"mpesa_reference": "SGK9Z8Y7X6"}, format="json").status_code, 400)

    def test_payout_cannot_be_marked_paid_before_session_completion(self):
        booking = self.booking()
        payout = Payout.objects.create(booking=booking, gross_kes=1000, commission_rate_percent=10)
        TherapistPayoutAccount.objects.create(therapist=self.therapist, phone="254712345678", account_name="Amina Otieno")
        response = self.a_client.post(
            f"/api/payments/admin/payouts/{payout.pk}/mark-paid/",
            {"mpesa_reference": "SGK9Z8Y7X6"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.PENDING)

    def test_admin_cannot_manually_mark_a_processing_b2c_payout_paid(self):
        booking = self.booking(Booking.Status.COMPLETED)
        payout = Payout.objects.create(
            booking=booking, gross_kes=1000, commission_rate_percent=10,
            status=Payout.Status.PROCESSING,
        )
        TherapistPayoutAccount.objects.create(
            therapist=self.therapist, phone="254712345678", account_name="Amina Otieno",
        )
        response = self.a_client.post(
            f"/api/payments/admin/payouts/{payout.pk}/mark-paid/",
            {"mpesa_reference": "SGK1A2B3C4"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.PROCESSING)

    def test_admin_can_pay_manually_after_a_payout_waits_over_15_minutes(self):
        from datetime import timedelta
        from django.utils import timezone
        booking = self.booking(Booking.Status.COMPLETED)
        payout = Payout.objects.create(
            booking=booking, gross_kes=1000, commission_rate_percent=10,
            status=Payout.Status.PROCESSING, last_attempt_at=timezone.now() - timedelta(minutes=20),
        )
        self.assertTrue(self.a_client.get("/api/payments/admin/payouts/").data[0]["can_reconcile"])
        response = self.a_client.post(
            f"/api/payments/admin/payouts/{payout.pk}/mark-paid/",
            {"mpesa_reference": "SGK1A2B3C4"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.PAID)

    def test_admin_can_reconcile_an_ambiguous_processing_payout(self):
        booking = self.booking(Booking.Status.COMPLETED)
        payout = Payout.objects.create(
            booking=booking, gross_kes=1000, commission_rate_percent=10,
            status=Payout.Status.PROCESSING,
            failure_reason="Safaricom's response was not received. Verify the transfer before retrying.",
        )
        response = self.a_client.get("/api/payments/admin/payouts/")
        self.assertTrue(response.data[0]["can_reconcile"])

        response = self.a_client.post(
            f"/api/payments/admin/payouts/{payout.pk}/mark-paid/",
            {"mpesa_reference": "SGK1A2B3C4"},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        payout.refresh_from_db()
        self.assertEqual((payout.status, payout.mpesa_reference), (Payout.Status.PAID, "SGK1A2B3C4"))
        self.assertEqual(LedgerEntry.objects.filter(booking=booking).count(), 2)

    @override_settings(
        DARAJA_CONSUMER_KEY="key",
        DARAJA_CONSUMER_SECRET="secret",
        DARAJA_SHORTCODE="600000",
        DARAJA_B2C_INITIATOR_NAME="begani",
        DARAJA_B2C_SECURITY_CREDENTIAL="encrypted-credential",
        DARAJA_CALLBACK_SECRET="test-callback-secret",
        DARAJA_B2C_RESULT_URL="https://begani.test/result/test-callback-secret/",
        DARAJA_B2C_TIMEOUT_URL="https://begani.test/timeout/test-callback-secret/",
    )
    def test_admin_can_retry_a_failed_payout(self):
        booking = self.booking(Booking.Status.COMPLETED)
        Payment.objects.create(booking=booking, amount=1000, status=Payment.Status.SUCCEEDED)
        payout = Payout.objects.create(
            booking=booking, gross_kes=1000, commission_rate_percent=10,
            status=Payout.Status.FAILED, failure_reason="Safaricom rejected the transfer.",
        )
        TherapistPayoutAccount.objects.create(
            therapist=self.therapist, phone="254712345678", account_name="Amina Otieno",
        )
        with mock.patch.object(
            daraja, "b2c_payment",
            return_value={"conversation_id": "AG_1", "originator_conversation_id": "ORG_1"},
        ) as send:
            response = self.a_client.post(f"/api/payments/admin/payouts/{payout.pk}/retry/")

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], Payout.Status.PROCESSING)
        send.assert_called_once_with(phone="254712345678", amount_kes=900, reference=str(payout.pk))

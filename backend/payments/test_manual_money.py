from rest_framework.test import APIClient

from accounts.models import User
from bookings.models import Booking
from notifications.models import Notification

from . import services
from .models import LedgerEntry, Payment, Payout, Refund, TherapistPayoutAccount
from .test_paystack import PaymentTestBase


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

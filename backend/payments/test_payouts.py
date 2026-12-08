import json

from rest_framework.test import APIClient

from accounts.models import User
from bookings.models import Booking
from counsellors.models import TherapistProfile
from notifications.models import Notification

from .models import LedgerEntry, Payout, TherapistPayoutAccount
from .test_daraja import PaymentTestBase


class PayoutTests(PaymentTestBase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user(email="payout-admin@example.com", password="x", role=User.Role.ADMIN)
        self.admin_client = APIClient()
        self.admin_client.force_authenticate(self.admin)
        self.therapist_client = APIClient()
        self.therapist_client.force_authenticate(self.therapist.user)

    def payout(self):
        booking = self.booking(Booking.Status.COMPLETED)
        return Payout.objects.create(booking=booking, gross_kes=1000, commission_rate_percent=10)

    def test_payout_account_save_masks_number_and_encrypts(self):
        response = self.therapist_client.put(
            "/api/payments/payout-account/",
            {"phone": "0712 345 678", "account_name": "Amina Otieno"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn("712345678", json.dumps(response.data))
        self.assertTrue(response.data["has_account"])
        self.assertEqual(TherapistPayoutAccount.objects.get().phone, "254712345678")
        self.assertTrue(self.therapist_client.get("/api/payments/payout-account/").data["has_account"])

    def test_payout_account_validation_and_roles(self):
        self.assertEqual(self.therapist_client.put(
            "/api/payments/payout-account/", {"phone": "123", "account_name": "Amina"}, format="json"
        ).status_code, 400)
        self.assertEqual(self.therapist_client.put(
            "/api/payments/payout-account/", {"phone": "0712345678", "account_name": "A"}, format="json"
        ).status_code, 400)
        self.assertEqual(self.client.get("/api/payments/payout-account/").status_code, 403)
        self.therapist.type = TherapistProfile.Type.SCHOOL
        self.therapist.save()
        self.assertEqual(self.therapist_client.get("/api/payments/payout-account/").status_code, 403)

    def test_admin_manual_payout_writes_ledger_and_notifies_once(self):
        payout = self.payout()
        url = f"/api/payments/admin/payouts/{payout.pk}/mark-paid/"
        self.assertEqual(self.admin_client.post(url, {"mpesa_reference": ""}, format="json").status_code, 400)
        response = self.admin_client.post(url, {"mpesa_reference": "SGK9Z8Y7X6"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.PAID)
        self.assertEqual(LedgerEntry.objects.filter(type=LedgerEntry.Type.PAYOUT_OUT).count(), 1)
        self.assertTrue(Notification.objects.filter(user=self.therapist.user, type="payout_sent").exists())
        self.assertEqual(self.admin_client.post(url, {"mpesa_reference": "SGK9Z8Y7X6"}, format="json").status_code, 400)

    def test_student_cannot_administer_payouts(self):
        self.assertEqual(self.client.get("/api/payments/admin/payouts/").status_code, 403)

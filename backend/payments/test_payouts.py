import json
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from bookings.models import Booking
from counsellors.models import TherapistProfile
from notifications.models import Notification

from . import daraja, services
from .models import LedgerEntry, Payment, Payout, TherapistPayoutAccount
from .test_payments import PaymentTestBase


class PayoutTests(PaymentTestBase):
    def setUp(self):
        super().setUp()
        self.t_client = APIClient()
        self.t_client.force_authenticate(self.therapist.user)

    def payout(self, status=Booking.Status.COMPLETED):
        b = self.booking(status)
        return Payout.objects.create(booking=b, gross_kes=1000, commission_rate_percent=10)

    def add_account(self):
        return TherapistPayoutAccount.objects.create(therapist=self.therapist, phone="254712345678", account_name="Amina Otieno")

    # --- account endpoint
    def test_account_save_masks_number_and_encrypts(self):
        r = self.t_client.put("/api/payments/payout-account/", {"phone": "0712 345 678", "account_name": "Amina Otieno"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertNotIn("712345678", json.dumps(r.data))
        self.assertTrue(r.data["has_account"])
        self.assertEqual(TherapistPayoutAccount.objects.get().phone, "254712345678")
        self.assertTrue(self.t_client.get("/api/payments/payout-account/").data["has_account"])

    def test_account_validation_and_roles(self):
        self.assertEqual(self.t_client.put("/api/payments/payout-account/", {"phone": "123", "account_name": "Amina"}, format="json").status_code, 400)
        self.assertEqual(self.t_client.put("/api/payments/payout-account/", {"phone": "0712345678", "account_name": "A"}, format="json").status_code, 400)
        self.assertEqual(self.client.get("/api/payments/payout-account/").status_code, 403)  # student
        self.therapist.type = TherapistProfile.Type.SCHOOL
        self.therapist.save()
        self.assertEqual(self.t_client.get("/api/payments/payout-account/").status_code, 403)

    def test_mark_payout_paid_writes_ledger_once(self):
        p = self.payout()
        services.mark_payout_paid(p, "SGK1A2B3C4")
        services.mark_payout_paid(p, "SGK1A2B3C4")
        p.refresh_from_db()
        self.assertEqual((p.status, p.mpesa_reference), ("paid", "SGK1A2B3C4"))
        self.assertEqual(LedgerEntry.objects.filter(type="payout_out").count(), 1)
        self.assertEqual(LedgerEntry.objects.get(type="payout_out").amount, 900)

    def test_manual_payout_rejects_an_already_recorded_receipt(self):
        first, second = self.payout(), self.payout()
        services.admin_mark_payout_paid(first.pk, "SGK1A2B3C4")
        with self.assertRaisesMessage(services.PayoutError, "already recorded"):
            services.admin_mark_payout_paid(second.pk, "SGK1A2B3C4")


class AutomaticPayoutTests(PaymentTestBase):
    b2c_settings = override_settings(
        DARAJA_CONSUMER_KEY="key",
        DARAJA_CONSUMER_SECRET="secret",
        DARAJA_SHORTCODE="600000",
        DARAJA_B2C_INITIATOR_NAME="begani",
        DARAJA_B2C_SECURITY_CREDENTIAL="encrypted-credential",
        DARAJA_CALLBACK_SECRET="test-callback-secret",
        DARAJA_B2C_RESULT_URL="https://begani.test/result/test-callback-secret/",
        DARAJA_B2C_TIMEOUT_URL="https://begani.test/timeout/test-callback-secret/",
    )

    def create_eligible_payout(self, booking_status=Booking.Status.COMPLETED):
        booking = self.booking(booking_status)
        Payment.objects.create(booking=booking, amount=1000, status=Payment.Status.SUCCEEDED)
        payout = Payout.objects.create(booking=booking, gross_kes=1000, commission_rate_percent=10)
        account = TherapistPayoutAccount.objects.create(
            therapist=self.therapist, phone="254712345678", account_name="Amina Otieno",
        )
        return booking, payout, account

    @b2c_settings
    def test_therapist_completion_triggers_the_b2c_transfer(self):
        booking, payout, _ = self.create_eligible_payout(Booking.Status.CONFIRMED)
        Booking.objects.filter(pk=booking.pk).update(starts_at=timezone.now() - timedelta(minutes=5))
        client = APIClient()
        client.force_authenticate(self.therapist.user)
        with mock.patch.object(
            daraja, "b2c_payment",
            return_value={"conversation_id": "AG_1", "originator_conversation_id": "ORG_1"},
        ) as send:
            response = client.post(
                f"/api/bookings/{booking.id}/status/",
                {"status": "completed"},
                format="json",
            )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["payout_status"], Payout.Status.PROCESSING)
        send.assert_called_once()
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.PROCESSING)

    @b2c_settings
    def test_completed_paid_session_starts_one_b2c_transfer(self):
        booking, payout, account = self.create_eligible_payout()
        with mock.patch.object(
            daraja, "b2c_payment",
            return_value={"conversation_id": "AG_1", "originator_conversation_id": "ORG_1"},
        ) as send:
            result = services.initiate_completed_booking_payout(booking.id)
            second_result = services.initiate_completed_booking_payout(booking.id)

        send.assert_called_once_with(phone=account.phone, amount_kes=900, reference=str(payout.id))
        payout.refresh_from_db()
        self.assertEqual((result.status, payout.status, payout.transfer_reference), ("processing", "processing", "AG_1"))
        self.assertEqual(second_result.status, Payout.Status.PROCESSING)

    @b2c_settings
    def test_b2c_callback_records_receipt_and_ledger_once(self):
        booking, payout, _ = self.create_eligible_payout()
        payout.status = Payout.Status.PROCESSING
        payout.transfer_reference = "AG_1"
        payout.save(update_fields=("status", "transfer_reference"))
        callback_payload = {
            "Result": {
                "ConversationID": "AG_1",
                "ResultCode": 0,
                "ResultDesc": "The service request is processed successfully.",
                "ResultParameters": {"ResultParameter": [{"Key": "TransactionReceipt", "Value": "SGK1A2B3C4"}]},
            },
        }

        self.assertEqual(daraja.parse_b2c_result(callback_payload)["conversation_id"], "AG_1")
        payout.refresh_from_db()
        self.assertEqual((payout.transfer_reference, payout.status), ("AG_1", Payout.Status.PROCESSING))
        self.assertTrue(services.apply_b2c_result(callback_payload))
        self.assertFalse(services.apply_b2c_result(callback_payload))

        payout.refresh_from_db()
        self.assertEqual((payout.status, payout.mpesa_reference), ("paid", "SGK1A2B3C4"))
        self.assertEqual(LedgerEntry.objects.filter(booking=booking).count(), 2)
        self.assertEqual(Notification.objects.filter(user=self.therapist.user, type="payout_sent").count(), 1)

    def test_b2c_callback_requires_the_secret(self):
        booking, payout, _ = self.create_eligible_payout()
        payout.status = Payout.Status.PROCESSING
        payout.transfer_reference = "AG_1"
        payout.save(update_fields=("status", "transfer_reference"))
        client = APIClient()

        response = client.post(
            "/api/payments/daraja/b2c/result/not-the-secret/",
            {"Result": {"ConversationID": "AG_1", "ResultCode": 0}},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.PROCESSING)

    def test_missing_b2c_credentials_do_not_send_or_mark_payout_paid(self):
        booking, payout, _ = self.create_eligible_payout()
        with override_settings(DARAJA_B2C_SECURITY_CREDENTIAL=""):
            with mock.patch.object(daraja, "b2c_payment") as send:
                result = services.initiate_completed_booking_payout(booking.id)

        send.assert_not_called()
        payout.refresh_from_db()
        self.assertEqual(result.status, Payout.Status.PENDING)
        self.assertIn("not configured", payout.failure_reason.lower())

    @b2c_settings
    def test_admin_can_read_safe_b2c_readiness_and_payout_totals(self):
        booking, payout, _ = self.create_eligible_payout()
        self.user.role = User.Role.ADMIN
        self.user.save(update_fields=("role",))
        admin = APIClient()
        admin.force_authenticate(self.user)
        response = admin.get("/api/payments/admin/payouts/configuration/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["ready"])
        self.assertEqual(response.data["summary"]["awaiting_count"], 1)
        self.assertNotIn("encrypted-credential", json.dumps(response.data))

    @b2c_settings
    def test_configuration_recovery_retries_only_payouts_blocked_by_setup(self):
        booking, payout, account = self.create_eligible_payout()
        payout.failure_reason = services.AUTOMATIC_PAYOUTS_NOT_CONFIGURED
        payout.save(update_fields=("failure_reason",))
        with mock.patch.object(
            daraja, "b2c_payment",
            return_value={"conversation_id": "AG_2", "originator_conversation_id": "ORG_2"},
        ) as send:
            result = services.retry_payouts_after_configuration_change()
        self.assertEqual(result, {"retried": 1})
        send.assert_called_once_with(phone=account.phone, amount_kes=900, reference=str(payout.id))

    @b2c_settings
    def test_ambiguous_network_error_keeps_payout_processing(self):
        booking, payout, _ = self.create_eligible_payout()
        with mock.patch.object(daraja, "b2c_payment", side_effect=daraja.DarajaError("timeout")):
            result = services.initiate_completed_booking_payout(booking.id)

        payout.refresh_from_db()
        self.assertEqual(result.status, Payout.Status.PROCESSING)
        self.assertIn("verify", payout.failure_reason.lower())

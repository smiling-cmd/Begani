import itertools
import json
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import StudentProfile, User
from activities.models import Activity, ActivityRegistration
from bookings.models import Booking
from counsellors.models import AvailabilitySlot, TherapistProfile
from notifications.models import Notification

from . import daraja, services
from .models import LedgerEntry, Payment, Payout, Refund
from .services import expire_unpaid_registrations

def make_student(email="pay-student@example.com"):
    user = User.objects.create_user(email=email, password="x", role=User.Role.STUDENT)
    return user, StudentProfile.objects.create(user=user, alias=email.split("@")[0])


class PaymentTestBase(TestCase):
    def setUp(self):
        self._ids = itertools.count(1)
        self.user, self.student = make_student()
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        t_user = User.objects.create_user(email="pay-t@example.com", password="x", role=User.Role.THERAPIST)
        self.therapist = TherapistProfile.objects.create(
            user=t_user, type=TherapistProfile.Type.PRIVATE, category=TherapistProfile.Category.COUNSELLOR,
            display_name="T", format=TherapistProfile.Format.ONLINE, fee_kes=1000,
        )

    def booking(self, status=Booking.Status.CONFIRMED):
        starts = timezone.now() + timedelta(days=2)
        slot = AvailabilitySlot.objects.create(therapist=self.therapist, starts_at=starts, ends_at=starts + timedelta(minutes=50))
        return Booking.objects.create(
            student=self.student, therapist=self.therapist, slot=slot, starts_at=starts, status=status,
            fee_kes_snapshot=1000, confirm_by=timezone.now() + timedelta(hours=48),
        )

    def activity_registration(self, fee=500, status=ActivityRegistration.Status.PENDING_PAYMENT):
        act = Activity.objects.create(
            title="Hike", type="hiking", starts_at=timezone.now() + timedelta(days=3),
            location_text="Ngong", capacity=10, fee_kes=fee,
        )
        return ActivityRegistration.objects.create(activity=act, student=self.student, status=status)

    def pay(self, url, phone="0712345678"):
        sent = {"checkout_request_id": f"ws_CO_{next(self._ids)}", "merchant_request_id": "m1", "message": "ok"}
        with mock.patch.object(daraja, "stk_push", return_value=sent) as m:
            r = self.client.post(url, {"phone": phone}, format="json")
        return r, m


def stk_result(state, code="", description=""):
    return {"state": state, "code": code, "description": description}


def callback(checkout_id, code=0, amount=1000, receipt="SGK1A2B3C4"):
    cb = {"MerchantRequestID": "m1", "CheckoutRequestID": checkout_id, "ResultCode": code, "ResultDesc": "x"}
    if code == 0:
        cb["CallbackMetadata"] = {"Item": [
            {"Name": "Amount", "Value": amount}, {"Name": "MpesaReceiptNumber", "Value": receipt}, {"Name": "PhoneNumber", "Value": 254712345678},
        ]}
    return {"Body": {"stkCallback": cb}}


class PhoneTests(TestCase):
    def test_normalize(self):
        for raw in ("0712345678", "712345678", "+254712345678", "254 712 345 678", "0112345678"):
            self.assertTrue(daraja.normalize_phone(raw).startswith("+254"), raw)
        self.assertEqual(daraja.normalize_phone("0712 345 678"), "+254712345678")
        for bad in ("", "12345", "0812345678", "+255712345678"):
            self.assertIsNone(daraja.normalize_phone(bad), bad)


class DarajaClientTests(TestCase):
    @override_settings(DARAJA_CALLBACK_SECRET="realsecret", DARAJA_B2C_RESULT_URL="https://api.test/b2c/result/wrong/",
                       DARAJA_B2C_TIMEOUT_URL="https://api.test/b2c/timeout/realsecret/", DARAJA_B2C_INITIATOR_NAME="testapi",
                       DARAJA_B2C_SECURITY_CREDENTIAL="cred", DARAJA_CONSUMER_KEY="k", DARAJA_CONSUMER_SECRET="s",
                       DARAJA_SHORTCODE="600984")
    def test_b2c_message_names_the_bad_setting_not_its_value(self):
        from payments import daraja
        self.assertEqual(daraja.b2c_problems(), ["DARAJA_B2C_RESULT_URL"])
        message = daraja.b2c_not_configured_message()
        self.assertIn("DARAJA_B2C_RESULT_URL", message)
        self.assertNotIn("realsecret", message)

    @override_settings(DARAJA_B2C_SHORTCODE="600984", DARAJA_SHORTCODE="174379")
    def test_b2c_uses_its_own_shortcode_when_set(self):
        from payments import daraja
        self.assertEqual(daraja.b2c_shortcode(), "600984")

    @override_settings(DARAJA_SHORTCODE="174379", DARAJA_PARTY_B="5123456", DARAJA_PASSKEY="pk",
                       DARAJA_TRANSACTION_TYPE="CustomerBuyGoodsOnline", DARAJA_CALLBACK_URL="https://x.test/cb/")
    def test_push_for_a_till_sends_party_b_and_transaction_type(self):
        reply = {"ResponseCode": "0", "CheckoutRequestID": "ws_CO_9", "MerchantRequestID": "m9"}
        with mock.patch.object(daraja, "_post", return_value=reply) as post:
            out = daraja.stk_push(phone="+254712345678", amount_kes=1000, reference="bgn_abc")
        payload = post.call_args.args[1]
        self.assertEqual(out["checkout_request_id"], "ws_CO_9")
        self.assertEqual((payload["TransactionType"], payload["PartyB"], payload["BusinessShortCode"]), ("CustomerBuyGoodsOnline", "5123456", "174379"))
        self.assertEqual((payload["PartyA"], payload["Amount"], payload["CallBackURL"]), ("254712345678", 1000, "https://x.test/cb/"))

    def test_push_refused_raises_with_message(self):
        with mock.patch.object(daraja, "_post", return_value={"errorMessage": "Bad Request - Invalid Amount"}):
            with self.assertRaisesMessage(daraja.DarajaError, "Invalid Amount"):
                daraja.stk_push(phone="+254712345678", amount_kes=1, reference="r")

    @override_settings(
        DARAJA_CONSUMER_KEY="key",
        DARAJA_CONSUMER_SECRET="secret",
        DARAJA_SHORTCODE="600000",
        DARAJA_B2C_INITIATOR_NAME="begani",
        DARAJA_B2C_SECURITY_CREDENTIAL="encrypted-credential",
        DARAJA_CALLBACK_SECRET="test-callback-secret",
        DARAJA_B2C_RESULT_URL="https://begani.test/result/test-callback-secret/",
        DARAJA_B2C_TIMEOUT_URL="https://begani.test/timeout/test-callback-secret/",
        DARAJA_B2C_COMMAND_ID="SalaryPayment",
    )
    def test_b2c_sandbox_uses_nominal_amount_and_production_uses_full_payout(self):
        response = {"ResponseCode": "0", "ConversationID": "AG_1", "OriginatorConversationID": "ORG_1"}
        with mock.patch.object(daraja, "_post", return_value=response) as post:
            with override_settings(DARAJA_ENV="sandbox"):
                result = daraja.b2c_payment(phone="0712345678", amount_kes=900, reference="payout-id")
            sandbox_payload = post.call_args.args[1]
            with override_settings(DARAJA_ENV="production"):
                production_result = daraja.b2c_payment(phone="0712345678", amount_kes=900, reference="payout-id")
            production_payload = post.call_args.args[1]

        self.assertEqual(post.call_args.args[0], "/mpesa/b2c/v3/paymentrequest")
        self.assertEqual(
            (sandbox_payload["PartyA"], sandbox_payload["PartyB"], sandbox_payload["Amount"]),
            ("600000", "254712345678", 1),
        )
        self.assertEqual(sandbox_payload["CommandID"], "SalaryPayment")
        self.assertEqual(production_payload["Amount"], 900)
        self.assertEqual((result["conversation_id"], result["originator_conversation_id"]), ("AG_1", "ORG_1"))
        self.assertEqual(production_result, result)

    def test_b2c_configuration_rejects_missing_secret_and_placeholder_urls(self):
        with override_settings(
            DARAJA_CONSUMER_KEY="key",
            DARAJA_CONSUMER_SECRET="secret",
            DARAJA_SHORTCODE="174379",
            DARAJA_B2C_INITIATOR_NAME="testapi",
            DARAJA_B2C_SECURITY_CREDENTIAL="encrypted-credential",
            DARAJA_CALLBACK_SECRET="",
            DARAJA_B2C_RESULT_URL="https://YOUR-BACKEND/api/payments/daraja/b2c/result/THE-SECRET/",
            DARAJA_B2C_TIMEOUT_URL="https://YOUR-BACKEND/api/payments/daraja/b2c/timeout/THE-SECRET/",
        ):
            self.assertFalse(daraja.b2c_configured())

    def test_b2c_result_callback_is_parsed(self):
        result = daraja.parse_b2c_result({
            "Result": {
                "ConversationID": "AG_1",
                "ResultCode": 0,
                "ResultDesc": "The service request is processed successfully.",
                "ResultParameters": {"ResultParameter": [{"Key": "TransactionReceipt", "Value": "SGK1A2B3C4"}]},
            },
        })
        self.assertEqual((result["conversation_id"], result["code"], result["receipt"]), ("AG_1", "0", "SGK1A2B3C4"))

    def test_query_states(self):
        with mock.patch.object(daraja, "_post", return_value={"errorCode": "500.001.1001", "errorMessage": "being processed"}):
            self.assertEqual(daraja.stk_query("x")["state"], "pending")
        with mock.patch.object(daraja, "_post", return_value={"ResultCode": "4999", "ResultDesc": "The transaction is still under processing"}):
            self.assertEqual(daraja.stk_query("x")["state"], "pending")
        with mock.patch.object(daraja, "_post", return_value={"ResultCode": "0", "ResultDesc": "ok"}):
            self.assertEqual(daraja.stk_query("x")["state"], "success")
        with mock.patch.object(daraja, "_post", return_value={"ResultCode": "1032", "ResultDesc": "cancelled"}):
            self.assertEqual(daraja.stk_query("x")["state"], "failed")

    def test_parse_callback(self):
        parsed = daraja.parse_callback(callback("ws_CO_1"))
        self.assertEqual((parsed["code"], parsed["amount"], parsed["receipt"]), ("0", 1000, "SGK1A2B3C4"))
        self.assertIsNone(daraja.parse_callback({"nope": 1}))


class BookingPaymentTests(PaymentTestBase):
    def test_start_payment_sends_prompt_to_the_number(self):
        b = self.booking()
        r, m = self.pay(f"/api/payments/booking/{b.id}/pay/")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["status"], "pending")
        self.assertEqual(m.call_args.kwargs["amount_kes"], 1)
        self.assertEqual(m.call_args.kwargs["phone"], "+254712345678")
        payment = Payment.objects.get()
        self.assertEqual((payment.provider, payment.checkout_request_id, payment.amount), ("daraja", "ws_CO_1", 1000))
        self.assertNotIn("0712345678", json.dumps(r.data, default=str))

    @override_settings(DARAJA_ENV="production")
    def test_production_prompt_uses_the_booking_fee(self):
        b = self.booking()
        response, push = self.pay(f"/api/payments/booking/{b.id}/pay/")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(push.call_args.kwargs["amount_kes"], 1000)

    def test_requires_confirmed_and_ownership_and_valid_phone(self):
        b = self.booking(Booking.Status.REQUESTED)
        self.assertEqual(self.pay(f"/api/payments/booking/{b.id}/pay/")[0].status_code, 409)
        b2 = self.booking()
        self.assertEqual(self.pay(f"/api/payments/booking/{b2.id}/pay/", phone="123")[0].status_code, 400)
        other, _ = make_student("other-pay@example.com")
        self.client.force_authenticate(other)
        self.assertEqual(self.pay(f"/api/payments/booking/{b2.id}/pay/")[0].status_code, 404)

    def test_inflight_payment_is_reused(self):
        b = self.booking()
        r1, _ = self.pay(f"/api/payments/booking/{b.id}/pay/")
        r2, m2 = self.pay(f"/api/payments/booking/{b.id}/pay/")
        self.assertEqual(r1.data["id"], r2.data["id"])
        m2.assert_not_called()
        self.assertEqual(Payment.objects.count(), 1)

    def test_poll_success_creates_ledger_payout_and_tells_counsellor_once(self):
        b = self.booking()
        r, _ = self.pay(f"/api/payments/booking/{b.id}/pay/")
        with mock.patch.object(daraja, "stk_query", return_value=stk_result("success", "0")):
            self.assertEqual(self.client.get(f"/api/payments/{r.data['id']}/").data["status"], "succeeded")
            self.client.get(f"/api/payments/{r.data['id']}/")
        self.assertEqual(LedgerEntry.objects.filter(type="payment_in").count(), 1)
        payout = Payout.objects.get(booking=b)
        self.assertEqual((payout.gross_kes, payout.commission_kes, payout.net_kes), (1000, 100, 900))
        self.assertEqual(Notification.objects.filter(user=self.therapist.user, type="booking_paid").count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.user, type="payment_received").count(), 1)
        self.assertEqual(self.client.get("/api/bookings/appointments/").data[0]["payment_status"], "paid")
        self.assertEqual(self.pay(f"/api/payments/booking/{b.id}/pay/")[0].status_code, 409)

    @override_settings(DARAJA_CALLBACK_SECRET="test-callback-secret")
    def test_callback_records_receipt_and_is_idempotent(self):
        b = self.booking()
        self.pay(f"/api/payments/booking/{b.id}/pay/")
        url = f"/api/payments/daraja/callback/{settings.DARAJA_CALLBACK_SECRET}/"
        for _ in range(2):
            res = APIClient().post(url, callback("ws_CO_1", amount=1), format="json")
            self.assertEqual(res.status_code, 200)
        payment = Payment.objects.get()
        self.assertEqual((payment.status, payment.mpesa_receipt), ("succeeded", "SGK1A2B3C4"))
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_callback_with_wrong_secret_is_refused(self):
        b = self.booking()
        self.pay(f"/api/payments/booking/{b.id}/pay/")
        res = APIClient().post("/api/payments/daraja/callback/wrong/", callback("ws_CO_1"), format="json")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(Payment.objects.get().status, "pending")

    def test_callback_amount_mismatch_fails(self):
        b = self.booking()
        self.pay(f"/api/payments/booking/{b.id}/pay/")
        services.apply_callback(callback("ws_CO_1", amount=5))
        self.assertEqual(Payment.objects.get().status, "failed")
        self.assertFalse(Payout.objects.exists())

    def test_cancelled_on_phone_then_retry_allowed(self):
        b = self.booking()
        r, _ = self.pay(f"/api/payments/booking/{b.id}/pay/")
        with mock.patch.object(daraja, "stk_query", return_value=stk_result("failed", "1032", "Request cancelled by user")):
            res = self.client.get(f"/api/payments/{r.data['id']}/")
        self.assertEqual(res.data["status"], "cancelled")
        self.assertIn("cancelled", res.data["message"])
        self.assertEqual(self.pay(f"/api/payments/booking/{b.id}/pay/")[0].status_code, 201)

    def test_timeout(self):
        b = self.booking()
        r, _ = self.pay(f"/api/payments/booking/{b.id}/pay/")
        Payment.objects.update(initiated_at=timezone.now() - timedelta(minutes=6))
        with mock.patch.object(daraja, "stk_query", return_value=stk_result("pending")):
            self.assertEqual(self.client.get(f"/api/payments/{r.data['id']}/").data["status"], "timed_out")

    def test_cancel_paid_booking_queues_refund_and_drops_payout(self):
        b = self.booking()
        self.pay(f"/api/payments/booking/{b.id}/pay/")
        services.apply_callback(callback("ws_CO_1", amount=1))
        res = self.client.post(f"/api/bookings/{b.id}/cancel/")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(Refund.objects.get().amount, 1000)
        self.assertFalse(Payout.objects.exists())

    def test_not_configured_returns_503(self):
        b = self.booking()
        with override_settings(DARAJA_CONSUMER_KEY=""):
            r = self.client.post(f"/api/payments/booking/{b.id}/pay/", {"phone": "0712345678"}, format="json")
        self.assertEqual(r.status_code, 503)

    def test_provider_refusal_returns_502_and_allows_retry(self):
        b = self.booking()
        with mock.patch.object(daraja, "stk_push", side_effect=daraja.DarajaError("Invalid Amount")):
            r = self.client.post(f"/api/payments/booking/{b.id}/pay/", {"phone": "0712345678"}, format="json")
        self.assertEqual((r.status_code, Payment.objects.get().status), (502, "failed"))
        self.assertEqual(self.pay(f"/api/payments/booking/{b.id}/pay/")[0].status_code, 201)

    def test_cannot_read_other_students_payment(self):
        b = self.booking()
        r, _ = self.pay(f"/api/payments/booking/{b.id}/pay/")
        other, _ = make_student("peek@example.com")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(f"/api/payments/{r.data['id']}/").status_code, 404)


class ActivityPaymentTests(PaymentTestBase):
    def test_paid_activity_uses_daraja_and_keeps_its_own_payment_record(self):
        reg = self.activity_registration(fee=500)

        response, push = self.pay(f"/api/payments/registration/{reg.id}/pay/")

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(push.call_args.kwargs["amount_kes"], 1)
        payment = Payment.objects.get()
        self.assertEqual((payment.registration_id, payment.booking_id, payment.amount, payment.provider), (reg.id, None, 500, "daraja"))

    def test_callback_registers_the_student_idempotently(self):
        reg = self.activity_registration()
        self.pay(f"/api/payments/registration/{reg.id}/pay/")
        for _ in range(2):
            services.apply_callback(callback("ws_CO_1", amount=1))
        reg.refresh_from_db()
        self.assertEqual(reg.status, ActivityRegistration.Status.REGISTERED)
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_paid_after_cancel_gets_refund(self):
        reg = self.activity_registration()
        self.pay(f"/api/payments/registration/{reg.id}/pay/")
        reg.status = ActivityRegistration.Status.CANCELLED
        reg.save()
        services.apply_callback(callback("ws_CO_1", amount=1))
        self.assertEqual(Refund.objects.count(), 1)
        reg.refresh_from_db()
        self.assertEqual(reg.status, ActivityRegistration.Status.CANCELLED)


class ActivityFlowTests(PaymentTestBase):
    def test_paid_activity_registers_as_pending_payment(self):
        act = Activity.objects.create(
            title="Trip", type="trip", starts_at=timezone.now() + timedelta(days=3),
            location_text="X", capacity=5, fee_kes=300,
        )
        r = self.client.post(f"/api/activities/{act.id}/register/")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["status"], r.data["payment_status"], r.data["fee_kes"]), ("pending_payment", "unpaid", 300))

    def test_free_activity_still_registers_directly(self):
        act = Activity.objects.create(
            title="Yoga", type="yoga", starts_at=timezone.now() + timedelta(days=3),
            location_text="X", capacity=5, fee_kes=0,
        )
        r = self.client.post(f"/api/activities/{act.id}/register/")
        self.assertEqual(r.data["status"], "registered")

    def test_unpaid_registration_expires(self):
        reg = self.activity_registration()
        ActivityRegistration.objects.filter(pk=reg.pk).update(registered_at=timezone.now() - timedelta(hours=1))
        expire_unpaid_registrations()
        reg.refresh_from_db()
        self.assertEqual(reg.status, ActivityRegistration.Status.CANCELLED)


class TherapistVisibilityTests(PaymentTestBase):
    def test_therapist_sees_payment_status(self):
        from bookings.serializers import TherapistBookingSerializer
        b = self.booking()
        self.pay(f"/api/payments/booking/{b.id}/pay/")
        self.assertEqual(TherapistBookingSerializer(b).data["payment_status"], "processing")
        services.apply_callback(callback("ws_CO_1", amount=1))
        self.assertEqual(TherapistBookingSerializer(Booking.objects.get(pk=b.pk)).data["payment_status"], "paid")

    def test_earnings_include_automatic_payout_receipt_and_date(self):
        booking = self.booking(Booking.Status.COMPLETED)
        payout = Payout.objects.create(
            booking=booking,
            gross_kes=1000,
            commission_rate_percent=10,
            status=Payout.Status.PAID,
            mpesa_reference="SGK1A2B3C4",
            paid_at=timezone.now(),
        )
        client = APIClient()
        client.force_authenticate(self.therapist.user)

        response = client.get("/api/payments/earnings/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["items"][0]["mpesa_reference"], payout.mpesa_reference)
        self.assertIsNotNone(response.data["items"][0]["paid_at"])


class SandboxDefaultsTests(TestCase):
    def test_sandbox_needs_only_the_key_and_secret(self):
        self.assertEqual(settings.DARAJA_ENV, "sandbox")
        self.assertEqual(settings.DARAJA_SHORTCODE, "174379")
        self.assertEqual(settings.DARAJA_TRANSACTION_TYPE, "CustomerPayBillOnline")
        with override_settings(DARAJA_CONSUMER_KEY="k", DARAJA_CONSUMER_SECRET="s"):
            self.assertTrue(daraja.configured())

    def test_password_matches_safaricoms_formula(self):
        import base64
        raw = base64.b64decode(daraja._password("20261210025200")).decode()
        self.assertEqual(raw, "174379" + settings.DARAJA_PASSKEY + "20261210025200")

import json
from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import StudentProfile, User
from activities.models import Activity, ActivityRegistration
from bookings.models import Booking
from counsellors.models import AvailabilitySlot, TherapistProfile

from . import daraja
from .models import LedgerEntry, Payment, Payout, Refund
from .services import expire_unpaid_registrations

KEY = "daraja-test-key"
STK_RESPONSE = {
    "ResponseCode": "0",
    "CheckoutRequestID": "ws_CO_test_123",
    "MerchantRequestID": "merchant_test_123",
    "ResponseDescription": "Success. Request accepted for processing",
}


def make_student(email="pay-student@example.com"):
    user = User.objects.create_user(email=email, password="x", role=User.Role.STUDENT)
    return user, StudentProfile.objects.create(user=user, alias=email.split("@")[0])


@override_settings(
    MPESA_ENVIRONMENT="sandbox",
    MPESA_CONSUMER_KEY=KEY,
    MPESA_CONSUMER_SECRET="daraja-test-secret",
    MPESA_SHORTCODE="174379",
    MPESA_PASSKEY="test-passkey",
    MPESA_CALLBACK_URL="https://begani.example/api/payments/daraja/callback/",
    MPESA_CALLBACK_TOKEN="callback-test-token",
)
class PaymentTestBase(TestCase):
    def setUp(self):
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
        with mock.patch.object(daraja, "stk_push", return_value=STK_RESPONSE) as call:
            response = self.client.post(url, {"phone": phone}, format="json")
        return response, call

    def callback_body(self, payment, *, result_code=0, amount=1000, receipt="ABC123"):
        metadata = []
        if amount is not None:
            metadata.append({"Name": "Amount", "Value": amount})
        if receipt:
            metadata.append({"Name": "MpesaReceiptNumber", "Value": receipt})
        return {
            "Body": {
                "stkCallback": {
                    "MerchantRequestID": payment.merchant_request_id,
                    "CheckoutRequestID": payment.checkout_request_id,
                    "ResultCode": result_code,
                    "ResultDesc": "The service request is processed successfully",
                    "CallbackMetadata": {"Item": metadata},
                }
            }
        }

    def callback(self, body, token="callback-test-token"):
        raw = json.dumps(body).encode()
        return APIClient().post(
            f"/api/payments/daraja/callback/?token={token}",
            raw,
            content_type="application/json",
        )


class PhoneTests(TestCase):
    def test_normalize(self):
        for raw in ("0712345678", "712345678", "+254712345678", "254 712 345 678", "0112345678"):
            self.assertTrue(daraja.normalize_phone(raw).startswith("+254"), raw)
        self.assertEqual(daraja.normalize_phone("0712 345 678"), "+254712345678")
        for bad in ("", "12345", "0812345678", "+255712345678"):
            self.assertIsNone(daraja.normalize_phone(bad), bad)


class BookingPaymentTests(PaymentTestBase):
    def test_therapist_confirms_before_student_can_pay(self):
        booking = self.booking(Booking.Status.REQUESTED)
        therapist_client = APIClient()
        therapist_client.force_authenticate(self.therapist.user)

        before_confirmation = self.client.post(
            f"/api/payments/booking/{booking.id}/pay/", {"phone": "0712345678"}, format="json"
        )
        self.assertEqual(before_confirmation.status_code, 409)

        confirmed = therapist_client.post(
            f"/api/bookings/{booking.id}/status/", {"status": "confirmed"}, format="json"
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        response, _ = self.pay(f"/api/payments/booking/{booking.id}/pay/")
        self.assertEqual(response.status_code, 201, response.data)

    def test_start_stk_push_and_store_checkout_ids(self):
        booking = self.booking()
        response, call = self.pay(f"/api/payments/booking/{booking.id}/pay/")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["status"], "pending")
        call.assert_called_once_with(phone="+254712345678", amount_kes=1000)
        payment = Payment.objects.get(pk=response.data["id"])
        self.assertEqual(payment.provider, "daraja")
        self.assertEqual((payment.checkout_request_id, payment.merchant_request_id), ("ws_CO_test_123", "merchant_test_123"))
        self.assertNotIn("0712345678", json.dumps(response.data, default=str))

    def test_invalid_phone_and_other_student_are_rejected(self):
        booking = self.booking()
        invalid = self.client.post(
            f"/api/payments/booking/{booking.id}/pay/", {"phone": "123"}, format="json"
        )
        self.assertEqual(invalid.status_code, 400)
        other, _ = make_student("other-pay@example.com")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.post(
            f"/api/payments/booking/{booking.id}/pay/", {"phone": "0712345678"}, format="json"
        ).status_code, 404)

    def test_inflight_payment_is_reused(self):
        booking = self.booking()
        response1, _ = self.pay(f"/api/payments/booking/{booking.id}/pay/")
        response2, push = self.pay(f"/api/payments/booking/{booking.id}/pay/")
        self.assertEqual(response1.data["id"], response2.data["id"])
        push.assert_not_called()
        self.assertEqual(Payment.objects.count(), 1)

    def test_daraja_query_success_creates_one_ledger_entry(self):
        booking = self.booking()
        response, _ = self.pay(f"/api/payments/booking/{booking.id}/pay/")
        payment = Payment.objects.get(pk=response.data["id"])
        result = {
            "CheckoutRequestID": payment.checkout_request_id,
            "ResponseCode": "0",
            "ResultCode": "0",
            "ResultDesc": "Success",
        }
        with mock.patch.object(daraja, "stk_query", return_value=result) as query:
            status_response = self.client.get(f"/api/payments/{payment.id}/")
            self.client.get(f"/api/payments/{payment.id}/")
        self.assertEqual(status_response.data["status"], "succeeded")
        query.assert_called_once_with(payment.checkout_request_id)
        self.assertEqual(LedgerEntry.objects.filter(type="payment_in").count(), 1)
        self.assertFalse(Payout.objects.filter(booking=booking).exists())
        self.assertEqual(self.client.get("/api/bookings/appointments/").data[0]["payment_status"], "paid")
        self.assertEqual(self.pay(f"/api/payments/booking/{booking.id}/pay/")[0].status_code, 409)

    def test_mismatched_query_id_does_not_settle(self):
        booking = self.booking()
        response, _ = self.pay(f"/api/payments/booking/{booking.id}/pay/")
        payment = Payment.objects.get(pk=response.data["id"])
        with mock.patch.object(daraja, "stk_query", return_value={"CheckoutRequestID": "other"}):
            status_response = self.client.get(f"/api/payments/{payment.id}/")
        self.assertEqual(status_response.status_code, 502)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_not_configured_returns_503(self):
        booking = self.booking()
        with override_settings(MPESA_CALLBACK_TOKEN=""):
            response = self.client.post(
                f"/api/payments/booking/{booking.id}/pay/", {"phone": "0712345678"}, format="json"
            )
        self.assertEqual(response.status_code, 503)

    def test_cannot_read_other_students_payment(self):
        booking = self.booking()
        response, _ = self.pay(f"/api/payments/booking/{booking.id}/pay/")
        other, _ = make_student("peek@example.com")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(f"/api/payments/{response.data['id']}/").status_code, 404)

    def test_paid_booking_cancellation_queues_refund(self):
        booking = self.booking()
        response, _ = self.pay(f"/api/payments/booking/{booking.id}/pay/")
        payment = Payment.objects.get(pk=response.data["id"])
        self.callback(self.callback_body(payment))
        cancelled = self.client.post(f"/api/bookings/{booking.id}/cancel/")
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(Refund.objects.get().amount, 1000)
        self.assertFalse(Payout.objects.exists())


class DarajaCallbackTests(PaymentTestBase):
    def test_callback_settles_and_is_idempotent(self):
        registration = self.activity_registration()
        response, _ = self.pay(f"/api/payments/registration/{registration.id}/pay/")
        payment = Payment.objects.get(pk=response.data["id"])
        body = self.callback_body(payment, amount=500, receipt="MPESA1")
        self.assertEqual(self.callback(body).status_code, 200)
        self.assertEqual(self.callback(body).status_code, 200)
        registration.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(registration.status, ActivityRegistration.Status.REGISTERED)
        self.assertEqual((payment.status, payment.mpesa_receipt), (Payment.Status.SUCCEEDED, "MPESA1"))
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_callback_requires_secret_token(self):
        self.assertEqual(self.callback({"Body": {}}, token="wrong").status_code, 401)

    def test_callback_amount_mismatch_fails_payment(self):
        registration = self.activity_registration()
        response, _ = self.pay(f"/api/payments/registration/{registration.id}/pay/")
        payment = Payment.objects.get(pk=response.data["id"])
        self.callback(self.callback_body(payment, amount=1))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertFalse(LedgerEntry.objects.exists())

    def test_failed_callback_and_retry(self):
        registration = self.activity_registration()
        response, _ = self.pay(f"/api/payments/registration/{registration.id}/pay/")
        payment = Payment.objects.get(pk=response.data["id"])
        self.callback(self.callback_body(payment, result_code=1032, amount=None, receipt=""))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        retried, _ = self.pay(f"/api/payments/registration/{registration.id}/pay/")
        self.assertEqual(retried.status_code, 201)

    def test_paid_after_cancel_creates_refund(self):
        registration = self.activity_registration()
        response, _ = self.pay(f"/api/payments/registration/{registration.id}/pay/")
        payment = Payment.objects.get(pk=response.data["id"])
        registration.status = ActivityRegistration.Status.CANCELLED
        registration.save()
        self.callback(self.callback_body(payment, amount=500))
        self.assertEqual(Refund.objects.count(), 1)

    def test_poll_marks_expired_prompt_timed_out(self):
        registration = self.activity_registration()
        response, _ = self.pay(f"/api/payments/registration/{registration.id}/pay/")
        payment = Payment.objects.get(pk=response.data["id"])
        Payment.objects.filter(pk=payment.pk).update(initiated_at=timezone.now() - timedelta(minutes=6))
        with mock.patch.object(daraja, "stk_query", side_effect=daraja.DarajaError("not found")):
            result = self.client.get(f"/api/payments/{payment.id}/")
        self.assertEqual(result.data["status"], Payment.Status.TIMED_OUT)


class DarajaClientTests(TestCase):
    @override_settings(
        MPESA_ENVIRONMENT="sandbox",
        MPESA_SHORTCODE="174379",
        MPESA_PASSKEY="passkey",
        MPESA_CALLBACK_URL="https://begani.example/callback",
        MPESA_CALLBACK_TOKEN="secret-token",
        MPESA_ACCOUNT_REFERENCE="Begani",
        MPESA_TRANSACTION_DESC="Payment",
    )
    def test_stk_push_builds_daraja_request(self):
        with mock.patch.object(daraja, "_request", return_value=STK_RESPONSE) as request:
            data = daraja.stk_push(phone="+254712345678", amount_kes=25)
        self.assertEqual(data["CheckoutRequestID"], "ws_CO_test_123")
        args = request.call_args
        self.assertEqual(args.args[:2], ("POST", "/mpesa/stkpush/v1/processrequest"))
        payload = args.kwargs["json"]
        self.assertEqual(payload["PhoneNumber"], "254712345678")
        self.assertEqual(payload["Amount"], 25)
        self.assertIn("token=secret-token", payload["CallBackURL"])

    @override_settings(MPESA_ENVIRONMENT="invalid")
    def test_invalid_environment_is_reported(self):
        with self.assertRaises(daraja.DarajaNotConfigured):
            daraja.base_url()


class ActivityFlowTests(PaymentTestBase):
    def test_paid_activity_registers_as_pending_payment(self):
        activity = Activity.objects.create(
            title="Trip", type="trip", starts_at=timezone.now() + timedelta(days=3),
            location_text="X", capacity=5, fee_kes=300,
        )
        response = self.client.post(f"/api/activities/{activity.id}/register/")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual((response.data["status"], response.data["payment_status"], response.data["fee_kes"]), ("pending_payment", "unpaid", 300))

    def test_free_activity_still_registers_directly(self):
        activity = Activity.objects.create(
            title="Yoga", type="yoga", starts_at=timezone.now() + timedelta(days=3),
            location_text="X", capacity=5, fee_kes=0,
        )
        response = self.client.post(f"/api/activities/{activity.id}/register/")
        self.assertEqual(response.data["status"], "registered")

    def test_unpaid_registration_expires(self):
        registration = self.activity_registration()
        ActivityRegistration.objects.filter(pk=registration.pk).update(registered_at=timezone.now() - timedelta(hours=1))
        expire_unpaid_registrations()
        registration.refresh_from_db()
        self.assertEqual(registration.status, ActivityRegistration.Status.CANCELLED)


class TherapistVisibilityAndAdminTests(PaymentTestBase):
    def test_therapist_sees_payment_status(self):
        booking = self.booking()
        response, _ = self.pay(f"/api/payments/booking/{booking.id}/pay/")
        payment = Payment.objects.get(pk=response.data["id"])
        from bookings.serializers import TherapistBookingSerializer
        self.assertEqual(TherapistBookingSerializer(booking).data["payment_status"], "processing")
        self.callback(self.callback_body(payment))
        booking.refresh_from_db()
        self.assertEqual(TherapistBookingSerializer(booking).data["payment_status"], "paid")

    def test_admin_mark_paid_writes_ledger_once(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory
        booking = self.booking()
        payout = Payout.objects.create(booking=booking, gross_kes=1000, commission_rate_percent=10)
        admin_obj = site._registry[Payout]
        request = RequestFactory().post("/")
        request.user = self.user
        request._messages = mock.MagicMock()
        admin_obj.mark_paid(request, Payout.objects.all())
        admin_obj.mark_paid(request, Payout.objects.all())
        payout.refresh_from_db()
        self.assertEqual(payout.status, "paid")
        self.assertEqual(LedgerEntry.objects.filter(type="payout_out").count(), 1)

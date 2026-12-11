import hmac
from decimal import Decimal

from django.conf import settings
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.throttles import PaymentStartThrottle
from activities.models import ActivityRegistration
from bookings.models import Booking
from counsellors.models import TherapistProfile

from . import daraja, services
from .models import Payment, TherapistPayoutAccount


class TherapistEarningsView(APIView):
    """Return a therapist's earnings, using Payout records when they exist.

    Sessions without a Payout row are reported as an estimate based on the
    configured platform commission so the UI never invents its own rate.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        therapist = getattr(request.user, "therapist_profile", None)
        if therapist is None:
            return Response(
                {"error": "Only therapists can view earnings."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if therapist.type == TherapistProfile.Type.SCHOOL:
            return Response(
                {"error": "School counsellor sessions are free, so there are no earnings."},
                status=status.HTTP_403_FORBIDDEN,
            )

        rate = Decimal(str(getattr(settings, "PLATFORM_COMMISSION_PERCENT", "10")))
        bookings = (
            Booking.objects.filter(therapist=therapist).filter(
                Q(status=Booking.Status.COMPLETED)
                | Q(status=Booking.Status.CANCELLED_BY_STUDENT, payout__isnull=False)  # late cancellations are still paid
            )
            .select_related("student", "payout")
            .order_by("-starts_at")
        )

        gross_kes = commission_kes = net_kes = paid_kes = 0
        estimated = False
        items = []

        for booking in bookings:
            payout = getattr(booking, "payout", None)
            if payout:
                gross = payout.gross_kes
                commission = payout.commission_kes
                net = payout.net_kes
                payout_status = payout.status
            else:
                estimated = True
                gross = booking.fee_kes_snapshot
                commission = int(gross * rate / 100)
                net = gross - commission
                payout_status = "pending"

            gross_kes += gross
            commission_kes += commission
            net_kes += net
            if payout_status == "paid":
                paid_kes += net

            items.append(
                {
                    "id": str(booking.id),
                    "starts_at": booking.starts_at,
                    "student_alias": booking.student.alias,
                    "gross_kes": gross,
                    "commission_kes": commission,
                    "net_kes": net,
                    "status": payout_status,
                    "mpesa_reference": payout.mpesa_reference if payout else "",
                    "paid_at": payout.paid_at if payout else None,
                    "failure_reason": payout.failure_reason if payout else "",
                }
            )

        # Sessions the student has already paid for that have not happened yet.
        upcoming = Booking.objects.filter(
            therapist=therapist,
            status=Booking.Status.CONFIRMED,
            payments__status=Payment.Status.SUCCEEDED,
        ).distinct()
        upcoming_count = upcoming.count()
        upcoming_net = sum(b.fee_kes_snapshot - int(b.fee_kes_snapshot * rate / 100) for b in upcoming)

        return Response(
            {
                "currency": "KES",
                "upcoming_paid_count": upcoming_count,
                "upcoming_paid_kes": upcoming_net,
                "commission_rate_percent": str(rate),
                "gross_kes": gross_kes,
                "commission_kes": commission_kes,
                "net_kes": net_kes,
                "paid_kes": paid_kes,
                "pending_kes": max(net_kes - paid_kes, 0),
                "estimated": estimated,
                "items": items,
            }
        )


# ---- Paying with M-Pesa ------------------------------------------------------------------

def _payment_payload(payment):
    return {
        "id": str(payment.id),
        "status": payment.status,
        "amount": payment.amount,
        "phone_masked": payment.phone_masked,
        "initiated_at": payment.initiated_at,
        "message": payment.result_description if payment.status in (Payment.Status.FAILED, Payment.Status.CANCELLED) else "",
    }


class _StartPaymentBase(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [PaymentStartThrottle]

    def start(self, request, **target):
        try:
            payment = services.start_payment(user=request.user, phone=request.data.get("phone", ""), **target)
        except services.PaymentError as exc:
            return Response({"detail": str(exc)}, status=exc.status)
        return Response(_payment_payload(payment), status=status.HTTP_201_CREATED)


class BookingPayView(_StartPaymentBase):
    def post(self, request, pk):
        student = getattr(request.user, "student_profile", None)
        booking = get_object_or_404(Booking, pk=pk, student=student) if student else None
        if booking is None:
            return Response({"detail": "Appointment not found."}, status=404)
        return self.start(request, booking=booking)


class RegistrationPayView(_StartPaymentBase):
    def post(self, request, pk):
        student = getattr(request.user, "student_profile", None)
        reg = get_object_or_404(ActivityRegistration, pk=pk, student=student) if student else None
        if reg is None:
            return Response({"detail": "Registration not found."}, status=404)
        return self.start(request, registration=reg)


class PaymentStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        student = getattr(request.user, "student_profile", None)
        payment = Payment.objects.filter(pk=pk).first()
        owner_ok = payment and student and (
            (payment.booking_id and payment.booking.student_id == student.pk)
            or (payment.registration_id and payment.registration.student_id == student.pk)
        )
        if not owner_ok:
            return Response({"detail": "Payment not found."}, status=404)
        return Response(_payment_payload(services.refresh_payment(payment)))


class DarajaCallbackView(APIView):
    """Safaricom posts the result of a prompt here. They don't sign it, so the secret in the URL is the check."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def post(self, request, secret):
        if not hmac.compare_digest(secret, settings.DARAJA_CALLBACK_SECRET):
            return Response(status=404)
        services.apply_callback(request.data if isinstance(request.data, dict) else {})
        return Response({"ResultCode": 0, "ResultDesc": "Accepted"})


class DarajaB2CResultView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def post(self, request, secret):
        if not hmac.compare_digest(secret, settings.DARAJA_CALLBACK_SECRET):
            return Response(status=404)
        services.apply_b2c_result(request.data if isinstance(request.data, dict) else {})
        return Response({"ResultCode": 0, "ResultDesc": "Accepted"})


class DarajaB2CTimeoutView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def post(self, request, secret):
        if not hmac.compare_digest(secret, settings.DARAJA_CALLBACK_SECRET):
            return Response(status=404)
        services.apply_b2c_result(request.data if isinstance(request.data, dict) else {}, timed_out=True)
        return Response({"ResultCode": 0, "ResultDesc": "Accepted"})


class PayoutAccountView(APIView):
    """A private therapist's M-Pesa number, so the university team knows where to send their pay.
    The full number is never sent back."""

    permission_classes = [IsAuthenticated]

    def _therapist(self, request):
        t = getattr(request.user, "therapist_profile", None)
        if t is None or t.type == TherapistProfile.Type.SCHOOL:
            return None
        return t

    def _payload(self, account):
        if account is None:
            return {"has_account": False, "phone_masked": "", "account_name": ""}
        return {"has_account": True, "phone_masked": services.mask_phone("+" + account.phone), "account_name": account.account_name}

    def get(self, request):
        t = self._therapist(request)
        if t is None:
            return Response({"detail": "Only private therapists have a payout account."}, status=403)
        return Response(self._payload(TherapistPayoutAccount.objects.filter(therapist=t).first()))

    def put(self, request):
        t = self._therapist(request)
        if t is None:
            return Response({"detail": "Only private therapists have a payout account."}, status=403)
        phone = daraja.normalize_phone(request.data.get("phone", ""))
        name = (request.data.get("account_name") or "").strip()
        if not phone:
            return Response({"detail": "Enter a valid Safaricom number, e.g. 0712 345 678."}, status=400)
        if len(name) < 3:
            return Response({"detail": "Enter the name registered on that M-Pesa line."}, status=400)
        account, _ = TherapistPayoutAccount.objects.get_or_create(therapist=t, defaults={"phone": phone[1:], "account_name": name})
        if account.phone != phone[1:] or account.account_name != name:
            account.phone, account.account_name = phone[1:], name[:120]
            account.save()
        services.initiate_pending_payouts_for_therapist(t.pk)
        return Response(self._payload(account))

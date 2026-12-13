"""University admin pages for money that is handled by hand: refunds owed to students and payouts owed to counsellors."""
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import status as http
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsUniversityAdmin
from administration.audit import log_admin_action

from . import daraja, services
from .models import Payment, Payout, Refund


def _when(dt):
    from django.utils import timezone
    return timezone.localtime(dt).strftime("%a %d %b, %H:%M")


def _refund_row(refund):
    owner = refund.booking or refund.registration
    if refund.booking_id:
        subject = f"Session with {refund.booking.therapist.display_name} on {_when(refund.booking.starts_at)}"
        kind = "session"
    else:
        subject = refund.registration.activity.title
        kind = "activity"
    return {
        "id": str(refund.id),
        "status": refund.status,
        "kind": kind,
        "subject": subject,
        "amount": refund.amount,
        "reason": refund.reason,
        "student_alias": owner.student.alias,
        "phone": refund.payment.phone_full or "",
        "phone_masked": refund.payment.phone_masked,
        "paid_receipt": refund.payment.mpesa_receipt,
        "requested_at": refund.requested_at,
        "completed_at": refund.completed_at,
        "mpesa_reference": refund.mpesa_reference,
        "admin_note": refund.admin_note,
    }


class AdminRefundListView(APIView):
    permission_classes = [IsUniversityAdmin]

    def get(self, request):
        qs = Refund.objects.select_related(
            "payment", "booking__therapist", "booking__student", "registration__activity", "registration__student",
        ).order_by("-requested_at")
        wanted = request.query_params.get("status")
        if wanted in (Refund.Status.PENDING, Refund.Status.SUCCEEDED):
            qs = qs.filter(status=wanted)
        return Response([_refund_row(r) for r in qs[:300]])


class AdminRefundCompleteView(APIView):
    permission_classes = [IsUniversityAdmin]

    def post(self, request, pk):
        try:
            refund = services.complete_refund(pk, request.user, request.data.get("mpesa_reference"), request.data.get("note", ""))
        except services.RefundError as exc:
            return Response({"error": str(exc)}, status=exc.status)
        log_admin_action(request, "refund_marked_sent", "refund", refund.pk)
        return Response(_refund_row(refund))


def _payout_row(payout):
    booking = payout.booking
    account = getattr(booking.therapist, "payout_account", None)
    return {
        "id": str(payout.id),
        "status": payout.status,
        "therapist_name": booking.therapist.display_name,
        "session_at": booking.starts_at,
        "student_alias": booking.student.alias,
        "gross_kes": payout.gross_kes,
        "commission_kes": payout.commission_kes,
        "net_kes": payout.net_kes,
        "phone": account.phone if account else "",
        "account_name": account.account_name if account else "",
        "has_account": account is not None,
        "mpesa_reference": payout.mpesa_reference,
        "paid_at": payout.paid_at,
        "transfer_reference": payout.transfer_reference or "",
        "last_attempt_at": payout.last_attempt_at,
        "failure_reason": payout.failure_reason,
        "can_reconcile": (payout.status == Payout.Status.PROCESSING and bool(payout.failure_reason)) or services.payout_is_stale(payout),
    }


class AdminPayoutConfigurationView(APIView):
    permission_classes = [IsUniversityAdmin]

    def get(self, request):
        configuration = daraja.b2c_configuration()
        payouts = Payout.objects.filter(booking__status__in=services.PAYABLE_BOOKING_STATUSES)
        month_start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        attention = payouts.filter(status__in=(Payout.Status.FAILED, Payout.Status.PROCESSING)).count()
        awaiting = payouts.exclude(status=Payout.Status.PAID).aggregate(amount=Sum("net_kes"))
        paid = payouts.filter(status=Payout.Status.PAID, paid_at__gte=month_start).aggregate(amount=Sum("net_kes"))
        return Response({
            **configuration,
            "summary": {
                "awaiting_count": payouts.exclude(status=Payout.Status.PAID).count(),
                "awaiting_kes": awaiting["amount"] or 0,
                "attention_count": attention,
                "paid_this_month_kes": paid["amount"] or 0,
            },
        })


def _received_payment_row(payment):
    if payment.booking_id:
        kind = "session"
        subject = f"Session with {payment.booking.therapist.display_name} on {_when(payment.booking.starts_at)}"
        student = payment.booking.student
    else:
        kind = "activity"
        subject = payment.registration.activity.title
        student = payment.registration.student
    return {
        "id": str(payment.id),
        "kind": kind,
        "student_alias": student.alias,
        "subject": subject,
        "fee_kes": payment.amount,
        "paid_at": payment.paid_at or payment.initiated_at,
        "receipt": payment.mpesa_receipt,
    }


class AdminReceivedPaymentsView(APIView):
    permission_classes = [IsUniversityAdmin]

    def get(self, request):
        payments = Payment.objects.filter(status=Payment.Status.SUCCEEDED).select_related(
            "booking__therapist", "booking__student",
            "registration__activity", "registration__student",
        ).order_by("-initiated_at")
        kind = request.query_params.get("kind")
        if kind == "session":
            payments = payments.filter(booking__isnull=False)
        elif kind == "activity":
            payments = payments.filter(registration__isnull=False)
        return Response([_received_payment_row(payment) for payment in payments[:300]])


class AdminPayoutListView(APIView):
    permission_classes = [IsUniversityAdmin]

    def get(self, request):
        qs = Payout.objects.filter(booking__status__in=services.PAYABLE_BOOKING_STATUSES).select_related(
            "booking__therapist__payout_account", "booking__student",
        ).order_by("booking__starts_at")
        wanted = request.query_params.get("status")
        if wanted == "paid":
            qs = qs.filter(status=Payout.Status.PAID).order_by("-paid_at")
        elif wanted != "all":
            qs = qs.exclude(status=Payout.Status.PAID)
        return Response([_payout_row(p) for p in qs[:300]])


class AdminPayoutMarkPaidView(APIView):
    permission_classes = [IsUniversityAdmin]

    def post(self, request, pk):
        try:
            payout = services.admin_mark_payout_paid(pk, request.data.get("mpesa_reference"))
        except services.PayoutError as exc:
            return Response({"error": str(exc)}, status=http.HTTP_400_BAD_REQUEST)
        log_admin_action(request, "payout_marked_paid", "payout", payout.pk)
        return Response(_payout_row(payout))


class AdminPayoutRetryView(APIView):
    permission_classes = [IsUniversityAdmin]

    def post(self, request, pk):
        try:
            services.admin_retry_payout(pk)
        except services.PayoutError as exc:
            return Response({"error": str(exc)}, status=http.HTTP_400_BAD_REQUEST)
        payout = Payout.objects.select_related(
            "booking__therapist__payout_account", "booking__student",
        ).get(pk=pk)
        log_admin_action(request, "payout_retry_requested", "payout", payout.pk)
        return Response(_payout_row(payout))

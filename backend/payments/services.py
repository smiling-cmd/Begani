import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from activities.models import ActivityRegistration
from bookings.models import Booking
from notifications.models import Notification

from . import daraja
from .models import LedgerEntry, Payment, Payout, Refund

PENDING_STATES = (Payment.Status.INITIATED, Payment.Status.PENDING)
TIMEOUT = timedelta(minutes=5)
REGISTRATION_HOLD = timedelta(minutes=30)


class PaymentError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def mask_phone(phone):
    return phone[:5] + "****" + phone[-3:]


def _target_filter(booking=None, registration=None):
    return {"booking": booking} if booking else {"registration": registration}


def expire_unpaid_registrations():
    cutoff = timezone.now() - REGISTRATION_HOLD
    stale = ActivityRegistration.objects.filter(
        status=ActivityRegistration.Status.PENDING_PAYMENT, registered_at__lte=cutoff
    ).exclude(payments__status__in=PENDING_STATES)
    stale.update(status=ActivityRegistration.Status.CANCELLED, cancelled_at=timezone.now())


def payment_status_for(obj, fee):
    """free / unpaid / processing / paid for a Booking or ActivityRegistration."""
    if not fee:
        return "free"
    payments = list(obj.payments.all())
    if any(p.status == Payment.Status.SUCCEEDED for p in payments):
        return "paid"
    now = timezone.now()
    if any(p.status in PENDING_STATES and now - p.initiated_at < TIMEOUT for p in payments):
        return "processing"
    return "unpaid"


def start_payment(*, user, phone, booking=None, registration=None):
    normalized = daraja.normalize_phone(phone)
    if not normalized:
        raise PaymentError("Enter a valid Safaricom number, e.g. 0712 345 678.")

    with transaction.atomic():
        if booking:
            booking = Booking.objects.select_for_update().get(pk=booking.pk)
            if booking.status != Booking.Status.CONFIRMED:
                raise PaymentError("The therapist must confirm this session before payment.", 409)
            if booking.starts_at <= timezone.now():
                raise PaymentError("This session has already started.", 409)
            amount = booking.fee_kes_snapshot
        else:
            registration = ActivityRegistration.objects.select_for_update().select_related("activity").get(pk=registration.pk)
            if registration.status != ActivityRegistration.Status.PENDING_PAYMENT:
                raise PaymentError("This registration is not waiting for payment.", 409)
            amount = registration.activity.fee_kes
        if amount <= 0:
            raise PaymentError("Nothing to pay for this one.", 409)

        flt = _target_filter(booking, registration)
        if Payment.objects.filter(status=Payment.Status.SUCCEEDED, **flt).exists():
            raise PaymentError("Already paid.", 409)
        now = timezone.now()
        inflight = Payment.objects.filter(
            provider="daraja",
            status__in=PENDING_STATES,
            initiated_at__gt=now - TIMEOUT,
            **flt,
        ).first()
        if inflight:
            return inflight

        payment = Payment.objects.create(
            amount=amount,
            reference="bgn_" + uuid.uuid4().hex[:24],
            phone_masked=mask_phone(normalized),
            phone_full=normalized,
            **flt,
        )

    try:
        data = daraja.stk_push(phone=normalized, amount_kes=amount)
    except daraja.DarajaNotConfigured:
        payment.status = Payment.Status.FAILED
        payment.result_description = "not configured"
        payment.save(update_fields=("status", "result_description"))
        raise PaymentError("Online payments are not available right now.", 503)
    except daraja.DarajaError as exc:
        payment.status = Payment.Status.FAILED
        payment.result_description = str(exc)[:255]
        payment.save(update_fields=("status", "result_description"))
        raise PaymentError(str(exc), 502)

    payment.provider = "daraja"
    payment.provider_status = "pending"
    payment.status = Payment.Status.PENDING
    payment.checkout_request_id = data["CheckoutRequestID"]
    payment.merchant_request_id = data["MerchantRequestID"]
    payment.save(update_fields=(
        "provider", "provider_status", "status", "checkout_request_id", "merchant_request_id",
    ))
    return payment


@transaction.atomic
def apply_result(reference, data, *, callback=False):
    """Idempotently apply a normalized Daraja callback or query result."""
    payment = Payment.objects.select_for_update().filter(reference=reference).first()
    if payment is None or payment.status in (Payment.Status.SUCCEEDED, Payment.Status.FAILED, Payment.Status.CANCELLED):
        return payment
    remote = data.get("status", "")
    payment.provider_status = str(remote)[:50]
    payment.last_checked_at = timezone.now()
    if callback:
        payment.raw_callback = data.get("raw_callback")
        payment.callback_received_at = timezone.now()

    if remote == "success":
        try:
            amount = int(data.get("amount_kes", -1))
        except (TypeError, ValueError):
            amount = -1
        if amount != payment.amount or data.get("currency", "KES") != "KES":
            payment.status = Payment.Status.FAILED
            payment.result_description = "amount mismatch"
            payment.save()
            return payment
        payment.status = Payment.Status.SUCCEEDED
        payment.paid_at = timezone.now()
        payment.mpesa_receipt = str(data.get("receipt_number") or "")[:100]
        payment.result_code = str(data.get("result_code") or "0")[:10]
        payment.result_description = str(data.get("result_description") or "paid")[:255]
        payment.save()
        _settle(payment)
    elif remote in ("failed", "abandoned", "reversed"):
        payment.status = Payment.Status.FAILED
        payment.result_code = str(data.get("result_code") or "")[:10]
        payment.result_description = str(data.get("result_description") or remote)[:255]
        payment.save()
    elif timezone.now() - payment.initiated_at > TIMEOUT:
        payment.status = Payment.Status.TIMED_OUT
        payment.save()
    else:
        payment.save()
    return payment


def _settle(payment):
    LedgerEntry.objects.create(
        booking=payment.booking, registration=payment.registration,
        type=LedgerEntry.Type.PAYMENT_IN, amount=payment.amount,
    )
    if payment.booking_id:
        booking = payment.booking
        if booking.status not in (Booking.Status.CONFIRMED, Booking.Status.REQUESTED):
            _create_refund(payment, "Paid after the session was cancelled.")
        else:
            Notification.objects.create(
                user=booking.therapist.user,
                type="payment_received",
                body=f"A student paid KES {payment.amount} for the confirmed session on {booking._when()}.",
            )
    else:
        reg = payment.registration
        if reg.status == ActivityRegistration.Status.PENDING_PAYMENT:
            reg.status = ActivityRegistration.Status.REGISTERED
            reg.save(update_fields=("status",))
        elif reg.status == ActivityRegistration.Status.CANCELLED:
            _create_refund(payment, "Paid after the registration was cancelled.")


def _refund_student_user(refund):
    owner = refund.booking or refund.registration
    return owner.student.user if owner else None


def _create_refund(payment, reason):
    refund, created = Refund.objects.get_or_create(
        payment=payment,
        defaults={
            "booking": payment.booking, "registration": payment.registration,
            "amount": payment.amount, "reason": reason,
        },
    )
    if created:
        user = _refund_student_user(refund)
        if user:
            Notification.objects.create(
                user=user,
                type="refund_requested",
                body=f"Your refund of KES {refund.amount:,} is on its way. The university team will send it to your M-Pesa and we'll tell you when it's done.",
            )
    return refund


class RefundError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@transaction.atomic
def complete_refund(refund_id, admin_user, reference, note=""):
    """An admin has sent the money back by M-Pesa: record the receipt code, ledger entry and tell the student."""
    refund = Refund.objects.select_for_update().select_related("payment").filter(pk=refund_id).first()
    if refund is None:
        raise RefundError("Refund not found.", 404)
    if refund.status == Refund.Status.SUCCEEDED:
        raise RefundError("This refund is already marked as sent.", 409)
    reference = (reference or "").strip().upper()
    if not 5 <= len(reference) <= 20 or not reference.isalnum():
        raise RefundError("Enter the M-Pesa confirmation code from the refund you sent (letters and numbers, e.g. SGK1A2B3C4).")
    refund.status = Refund.Status.SUCCEEDED
    refund.completed_at = timezone.now()
    refund.mpesa_reference = reference
    refund.admin_note = (note or "").strip()[:255]
    refund.handled_by = admin_user
    refund.save(update_fields=("status", "completed_at", "mpesa_reference", "admin_note", "handled_by"))
    LedgerEntry.objects.create(
        booking=refund.booking, registration=refund.registration,
        type=LedgerEntry.Type.REFUND_OUT, amount=refund.amount,
    )
    user = _refund_student_user(refund)
    if user:
        Notification.objects.create(
            user=user,
            type="refund_sent",
            body=f"We've sent your refund of KES {refund.amount:,} to your M-Pesa. Reference {reference}.",
        )
    return refund


def request_refund_if_paid(*, booking=None, registration=None, reason):
    """Queue a refund for a succeeded payment; cancel any unpaid payout."""
    payment = Payment.objects.filter(status=Payment.Status.SUCCEEDED, **_target_filter(booking, registration)).first()
    if not payment:
        return None
    if booking:
        Payout.objects.filter(booking=booking, status=Payout.Status.PENDING).delete()
    _create_refund(payment, reason)
    return payment


def refresh_payment(payment):
    """Poll Daraja when the callback has not arrived yet."""
    if payment.status not in PENDING_STATES:
        return payment
    if payment.provider != "daraja":
        payment.status = Payment.Status.FAILED
        payment.result_description = "This payment provider is no longer supported."
        payment.save(update_fields=("status", "result_description"))
        return payment
    if payment.last_checked_at and timezone.now() - payment.last_checked_at < timedelta(seconds=2):
        return payment
    try:
        data = daraja.stk_query(payment.checkout_request_id)
    except daraja.DarajaError:
        payment.last_checked_at = timezone.now()
        payment.save(update_fields=("last_checked_at",))
        if timezone.now() - payment.initiated_at > TIMEOUT:
            apply_result(payment.reference, {"status": "pending"})
            payment.refresh_from_db()
        return payment
    if data.get("CheckoutRequestID") != payment.checkout_request_id:
        raise PaymentError("The M-Pesa payment response did not match this checkout.", 502)
    result_code = data.get("ResultCode")
    if result_code is None:
        normalized = {"status": "pending"}
    elif str(result_code) == "0":
        normalized = {
            "status": "success",
            "amount_kes": payment.amount,
            "currency": "KES",
            "result_code": result_code,
            "result_description": data.get("ResultDesc", ""),
        }
    else:
        normalized = {
            "status": "failed",
            "result_code": result_code,
            "result_description": data.get("ResultDesc", ""),
        }
    apply_result(payment.reference, normalized)
    payment.refresh_from_db()
    return payment


# ---- Manual therapist payouts -------------------------------------------------------------

class PayoutError(Exception):
    pass


PAYABLE_BOOKING_STATUSES = (Booking.Status.COMPLETED, Booking.Status.CANCELLED_BY_STUDENT)


def mark_payout_paid(payout, reference=""):
    """Idempotent: write ledger entries only the first time a payout becomes paid."""
    if payout.status == Payout.Status.PAID:
        return payout
    payout.status = Payout.Status.PAID
    payout.paid_at = timezone.now()
    payout.failure_reason = ""
    if reference:
        payout.mpesa_reference = reference[:100]
    payout.save(update_fields=("status", "paid_at", "failure_reason", "mpesa_reference"))
    LedgerEntry.objects.create(booking=payout.booking, type=LedgerEntry.Type.PAYOUT_OUT, amount=payout.net_kes)
    LedgerEntry.objects.create(booking=payout.booking, type=LedgerEntry.Type.COMMISSION, amount=payout.commission_kes)
    return payout


def queue_payout_for_booking(booking_id):
    """Create one manual payout record after a paid session or late cancellation."""
    def _go():
        booking = Booking.objects.filter(
            pk=booking_id, status__in=PAYABLE_BOOKING_STATUSES
        ).first()
        if booking is None or not Payment.objects.filter(
            booking=booking, status=Payment.Status.SUCCEEDED
        ).exists():
            return
        rate = Decimal(str(getattr(settings, "PLATFORM_COMMISSION_PERCENT", "10")))
        gross = booking.fee_kes_snapshot
        commission = int(gross * rate / 100)
        Payout.objects.get_or_create(
            booking=booking,
            defaults={
                "gross_kes": gross,
                "commission_rate_percent": rate,
                "commission_kes": commission,
                "net_kes": gross - commission,
            },
        )
    transaction.on_commit(_go)


@transaction.atomic
def admin_mark_payout_paid(payout_id, reference):
    """An admin paid the counsellor by M-Pesa: record the receipt and tell the counsellor."""
    payout = Payout.objects.select_for_update().select_related("booking", "booking__therapist__user").filter(pk=payout_id).first()
    if payout is None:
        raise PayoutError("Payout not found.")
    if payout.status == Payout.Status.PAID:
        raise PayoutError("This payout is already marked as paid.")
    reference = (reference or "").strip().upper()
    if not 5 <= len(reference) <= 20 or not reference.isalnum():
        raise PayoutError("Enter the M-Pesa confirmation code from the payment you sent (letters and numbers, e.g. SGK1A2B3C4).")
    mark_payout_paid(payout, reference)
    local = timezone.localtime(payout.booking.starts_at).strftime("%a %d %b")
    Notification.objects.create(
        user=payout.booking.therapist.user,
        type="payout_sent",
        body=f"You've been paid KES {payout.net_kes:,} for your session on {local}. Reference {reference}.",
    )
    return payout

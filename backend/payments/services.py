import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from activities.models import ActivityRegistration
from bookings.models import Booking
from counsellors.models import TherapistProfile
from notifications.models import Notification

from . import daraja
from .daraja import mask_phone  # noqa: F401  (re-exported for views)
from .models import LedgerEntry, Payment, Payout, Refund, TherapistPayoutAccount

PENDING_STATES = (Payment.Status.INITIATED, Payment.Status.PENDING)
TIMEOUT = timedelta(minutes=5)
REGISTRATION_HOLD = timedelta(minutes=30)


class PaymentError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _target_filter(booking=None, registration=None):
    return {"booking": booking} if booking else {"registration": registration}


def _daraja_amount(amount):
    """Use a nominal charge in sandbox while keeping the full booking fee in app records."""
    return 1 if settings.DARAJA_ENV == "sandbox" else amount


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


# What a student sees for the result codes Safaricom sends most often.
FAILURE_MESSAGES = {
    "1": "Your M-Pesa balance is too low for this payment.",
    "1001": "That number has another M-Pesa request open. Wait a minute and try again.",
    "1019": "The prompt expired. Please try again.",
    "1025": "The prompt could not be sent to your phone. Please try again.",
    "1032": "You cancelled the payment on your phone.",
    "1037": "The prompt timed out before you entered your PIN.",
    "2001": "The M-Pesa PIN you entered was wrong.",
}


def start_payment(*, user, phone, booking=None, registration=None):
    """Send an M-Pesa prompt to `phone`. One prompt at a time per booking or registration."""
    normalized = daraja.normalize_phone(phone)
    if not normalized:
        raise PaymentError("Enter a valid Safaricom number, e.g. 0712 345 678.")

    with transaction.atomic():
        if booking:
            booking = Booking.objects.select_for_update().get(pk=booking.pk)
            if booking.status != Booking.Status.CONFIRMED:
                raise PaymentError("You can pay once your counsellor has confirmed the session.", 409)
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
        inflight = Payment.objects.filter(status__in=PENDING_STATES, initiated_at__gt=timezone.now() - TIMEOUT, **flt).first()
        if inflight:
            return inflight

        payment = Payment.objects.create(
            amount=amount, provider="daraja", reference="bgn_" + uuid.uuid4().hex[:24],
            phone_masked=mask_phone(normalized), phone_full=normalized, **flt,
        )

    try:
        sent = daraja.stk_push(phone=normalized, amount_kes=_daraja_amount(amount), reference=payment.reference)
    except daraja.DarajaNotConfigured:
        _fail(payment, "not configured")
        raise PaymentError("Online payments are not available right now.", 503)
    except daraja.DarajaError as exc:
        _fail(payment, str(exc))
        raise PaymentError(str(exc), 502)

    payment.checkout_request_id = sent["checkout_request_id"]
    payment.merchant_request_id = sent["merchant_request_id"]
    payment.provider_status = "sent"
    payment.status = Payment.Status.PENDING
    payment.save(update_fields=("checkout_request_id", "merchant_request_id", "provider_status", "status"))
    return payment


def _fail(payment, reason):
    payment.status = Payment.Status.FAILED
    payment.result_description = reason[:255]
    payment.save(update_fields=("status", "result_description"))


@transaction.atomic
def apply_result(checkout_request_id, *, code, description="", amount=None, receipt="", raw=None):
    """Record how a prompt ended (Safaricom's callback or our own query). Safe to call more than once."""
    payment = Payment.objects.select_for_update().filter(checkout_request_id=checkout_request_id).first()
    if payment is None or payment.status not in PENDING_STATES:
        return payment
    now = timezone.now()
    code = str(code)
    payment.result_code = code[:10]
    payment.last_checked_at = now
    if raw is not None:
        payment.raw_callback = raw
        payment.callback_received_at = now

    if code == "0":
        if amount is not None and int(float(amount)) != _daraja_amount(payment.amount):
            payment.status = Payment.Status.FAILED
            payment.result_description = "amount mismatch"
            payment.save()
            return payment
        payment.status = Payment.Status.SUCCEEDED
        payment.paid_at = now
        payment.mpesa_receipt = receipt[:100]
        payment.provider_status = "paid"
        payment.result_description = "paid"
        payment.save()
        _settle(payment)
    elif code:
        payment.status = Payment.Status.CANCELLED if code == "1032" else Payment.Status.FAILED
        payment.provider_status = "failed"
        payment.result_description = (FAILURE_MESSAGES.get(code) or description or "The payment didn't go through.")[:255]
        payment.save()
    elif now - payment.initiated_at > TIMEOUT:
        payment.status = Payment.Status.TIMED_OUT
        payment.save()
    else:
        payment.save()
    return payment


def apply_callback(payload):
    """Handle Safaricom's callback JSON. Returns False if it isn't one."""
    parsed = daraja.parse_callback(payload)
    if parsed is None:
        return False
    apply_result(
        parsed["checkout_request_id"], code=parsed["code"], description=parsed["description"],
        amount=parsed["amount"], receipt=parsed["receipt"], raw=payload,
    )
    return True


def _settle(payment):
    LedgerEntry.objects.create(
        booking=payment.booking, registration=payment.registration,
        type=LedgerEntry.Type.PAYMENT_IN, amount=payment.amount,
    )
    if payment.booking_id:
        booking = payment.booking
        if booking.status in (Booking.Status.CONFIRMED, Booking.Status.REQUESTED):
            rate = Decimal(str(getattr(settings, "PLATFORM_COMMISSION_PERCENT", "10")))
            Payout.objects.get_or_create(
                booking=booking,
                defaults={"gross_kes": payment.amount, "commission_rate_percent": rate},
            )
            when = timezone.localtime(booking.starts_at).strftime("%a %d %b at %H:%M")
            Notification.objects.create(
                user=booking.therapist.user,
                type="booking_paid",
                body=f"{booking.student.alias} has paid KES {payment.amount:,}. Your session on {when} is secured.",
            )
        else:
            _create_refund(payment, "Paid after the session was cancelled.")
    else:
        reg = payment.registration
        if reg.status == ActivityRegistration.Status.PENDING_PAYMENT:
            reg.status = ActivityRegistration.Status.REGISTERED
            reg.save(update_fields=("status",))
        elif reg.status == ActivityRegistration.Status.CANCELLED:
            _create_refund(payment, "Paid after the registration was cancelled.")

    owner = payment.booking or payment.registration
    Notification.objects.create(
        user=owner.student.user,
        type="payment_received",
        body="Your M-Pesa payment has been confirmed. Check your Begani account for the updated status.",
    )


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
    """Ask Safaricom how the prompt ended. Needed on localhost, where their callback can't reach us."""
    if payment.status not in PENDING_STATES:
        return payment
    now = timezone.now()
    if payment.last_checked_at and now - payment.last_checked_at < timedelta(seconds=3):
        return payment
    if payment.checkout_request_id:
        try:
            result = daraja.stk_query(payment.checkout_request_id)
        except daraja.DarajaError:
            result = None  # a blip: keep waiting until the timeout below
        if result and result["state"] != "pending":
            apply_result(payment.checkout_request_id, code=result["code"], description=result["description"])
            payment.refresh_from_db()
    if payment.status in PENDING_STATES:
        payment.last_checked_at = now
        if now - payment.initiated_at > TIMEOUT:
            payment.status = Payment.Status.TIMED_OUT
        payment.save(update_fields=("last_checked_at", "status"))
    return payment


# ---- Payouts to therapists (an admin pays by M-Pesa and records the code) ----------------

class PayoutError(Exception):
    pass


# A session the student cancelled less than 24 hours ahead is paid like a completed one
# (its payout is only kept when no refund was issued).
PAYABLE_BOOKING_STATUSES = (Booking.Status.COMPLETED, Booking.Status.CANCELLED_BY_STUDENT)

AUTOMATIC_PAYOUTS_NOT_CONFIGURED = daraja.AUTOMATIC_PAYOUTS_NOT_CONFIGURED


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


def initiate_completed_booking_payout(booking_id):
    """Start one B2C transfer after a paid session is completed."""
    with transaction.atomic():
        booking = (
            Booking.objects.select_for_update()
            .select_related("therapist__user")
            .filter(pk=booking_id)
            .first()
        )
        if booking is None:
            raise PayoutError("Booking not found.")
        if booking.status != Booking.Status.COMPLETED:
            raise PayoutError("This session is not completed.")
        if booking.therapist.type == TherapistProfile.Type.SCHOOL:
            return None
        payment = Payment.objects.filter(booking=booking, status=Payment.Status.SUCCEEDED).order_by("-paid_at").first()
        if payment is None:
            return None
        payout, _ = Payout.objects.select_for_update().get_or_create(
            booking=booking,
            defaults={
                "gross_kes": payment.amount,
                "commission_rate_percent": Decimal(str(getattr(settings, "PLATFORM_COMMISSION_PERCENT", "10"))),
            },
        )
        if payout.status in (Payout.Status.PAID, Payout.Status.PROCESSING, Payout.Status.AWAITING_OTP):
            return payout

        account = TherapistPayoutAccount.objects.filter(therapist_id=booking.therapist_id).first()
        if account is None:
            payout.status = Payout.Status.PENDING
            payout.failure_reason = "Add an M-Pesa payout number to enable automatic payments."
            payout.save(update_fields=("status", "failure_reason"))
            return payout
        if not daraja.b2c_configured():
            payout.status = Payout.Status.PENDING
            payout.failure_reason = daraja.b2c_not_configured_message()
            payout.save(update_fields=("status", "failure_reason"))
            return payout

        payout.status = Payout.Status.PROCESSING
        payout.transfer_reference = None
        payout.transfer_code = ""
        payout.failure_reason = ""
        payout.last_attempt_at = timezone.now()
        payout.save(update_fields=("status", "transfer_reference", "transfer_code", "failure_reason", "last_attempt_at"))
        recipient_phone = account.phone
        payout_amount = payout.net_kes
        payout_id = payout.pk

    try:
        transfer = daraja.b2c_payment(
            phone=recipient_phone,
            amount_kes=payout_amount,
            reference=str(payout_id),
        )
    except daraja.DarajaNotConfigured as exc:
        status_value = Payout.Status.PENDING
        reason = str(exc)
    except daraja.DarajaRejected as exc:
        status_value = Payout.Status.FAILED
        reason = str(exc)
    except daraja.DarajaError:
        # A network timeout can happen after Safaricom accepted a transfer.
        # Keep it processing so nobody accidentally sends the money twice.
        status_value = Payout.Status.PROCESSING
        reason = "Safaricom's response was not received. Verify the transfer before retrying."
    else:
        with transaction.atomic():
            payout = Payout.objects.select_for_update().get(pk=payout_id)
            if payout.status != Payout.Status.PROCESSING:
                return payout
            payout.transfer_reference = transfer["conversation_id"]
            payout.transfer_code = transfer["originator_conversation_id"][:64]
            payout.failure_reason = ""
            payout.save(update_fields=("transfer_reference", "transfer_code", "failure_reason"))
            return payout

    with transaction.atomic():
        payout = Payout.objects.select_for_update().get(pk=payout_id)
        if payout.status == Payout.Status.PROCESSING and not payout.transfer_reference:
            payout.status = status_value
            payout.failure_reason = reason[:255]
            payout.save(update_fields=("status", "failure_reason"))
        return payout


@transaction.atomic
def apply_b2c_result(payload, *, timed_out=False):
    """Apply a Daraja B2C callback once, recording the M-Pesa receipt as payout evidence."""
    parsed = daraja.parse_b2c_result(payload)
    if parsed is None:
        return False
    payout = Payout.objects.select_for_update().select_related(
        "booking__therapist__user", "booking__student",
    ).filter(transfer_reference=parsed["conversation_id"]).first()
    if payout is None or payout.status != Payout.Status.PROCESSING:
        return False
    if timed_out or parsed["code"] != "0":
        payout.status = Payout.Status.FAILED
        payout.failure_reason = (parsed["description"] or "Safaricom could not complete the payout.")[:255]
        payout.save(update_fields=("status", "failure_reason"))
        return True
    if not parsed["receipt"]:
        payout.failure_reason = "Safaricom reported success without a receipt. Reconcile before marking paid."
        payout.save(update_fields=("failure_reason",))
        return True

    mark_payout_paid(payout, parsed["receipt"])
    local = timezone.localtime(payout.booking.starts_at).strftime("%a %d %b")
    Notification.objects.create(
        user=payout.booking.therapist.user,
        type="payout_sent",
        body=f"You've been paid KES {payout.net_kes:,} for your session on {local}. M-Pesa receipt {parsed['receipt']}.",
    )
    return True


def initiate_pending_payouts_for_therapist(therapist_id):
    booking_ids = Payout.objects.filter(
        booking__therapist_id=therapist_id,
        booking__status=Booking.Status.COMPLETED,
        status=Payout.Status.PENDING,
    ).values_list("booking_id", flat=True)
    return [initiate_completed_booking_payout(booking_id) for booking_id in booking_ids]


@transaction.atomic
def admin_mark_payout_paid(payout_id, reference):
    """An admin paid the counsellor by M-Pesa: record the receipt and tell the counsellor."""
    payout = Payout.objects.select_for_update().select_related("booking", "booking__therapist__user").filter(pk=payout_id).first()
    if payout is None:
        raise PayoutError("Payout not found.")
    if payout.status == Payout.Status.PAID:
        raise PayoutError("This payout is already marked as paid.")
    if payout.status == Payout.Status.AWAITING_OTP or (
        payout.status == Payout.Status.PROCESSING and not payout.failure_reason
    ):
        raise PayoutError("The automatic payout is still processing. Wait for Safaricom's result before recording a manual payment.")
    if payout.booking.status not in PAYABLE_BOOKING_STATUSES:
        raise PayoutError("This session is not yet eligible for a counsellor payout.")
    reference = (reference or "").strip().upper()
    if not 5 <= len(reference) <= 20 or not reference.isalnum():
        raise PayoutError("Enter the M-Pesa confirmation code from the payment you sent (letters and numbers, e.g. SGK1A2B3C4).")
    if Payout.objects.filter(mpesa_reference=reference).exclude(pk=payout.pk).exists():
        raise PayoutError("That M-Pesa code is already recorded on another payout. Check the code and try again.")
    mark_payout_paid(payout, reference)
    local = timezone.localtime(payout.booking.starts_at).strftime("%a %d %b")
    Notification.objects.create(
        user=payout.booking.therapist.user,
        type="payout_sent",
        body=f"You've been paid KES {payout.net_kes:,} for your session on {local}. Reference {reference}.",
    )
    return payout


def admin_retry_payout(payout_id):
    payout = Payout.objects.select_related("booking").filter(pk=payout_id).first()
    if payout is None:
        raise PayoutError("Payout not found.")
    if payout.status not in (Payout.Status.PENDING, Payout.Status.FAILED):
        raise PayoutError("Only pending or failed payouts can be retried.")
    return initiate_completed_booking_payout(payout.booking_id)


def retry_payouts_after_configuration_change():
    """Once automatic payouts are set up, retry the payouts that were only waiting for that setup.

    Safe to run repeatedly: payouts blocked for any other reason (no payout number, a failed transfer)
    are left alone, and a payout already processing or paid is never sent twice.
    """
    if not daraja.b2c_configured():
        return {"retried": 0}
    blocked = Payout.objects.filter(
        status=Payout.Status.PENDING,
        failure_reason__startswith=AUTOMATIC_PAYOUTS_NOT_CONFIGURED,
        booking__status__in=PAYABLE_BOOKING_STATUSES,
    ).values_list("booking_id", flat=True)
    retried = 0
    for booking_id in list(blocked):
        payout = initiate_completed_booking_payout(booking_id)
        if payout is not None and payout.status != Payout.Status.PENDING:
            retried += 1
    return {"retried": retried}

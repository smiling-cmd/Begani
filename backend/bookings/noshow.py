from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from notifications.models import Notification
from payments.services import request_refund_if_paid

from .models import Booking, NoShowReport


class NoShowError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def can_report(booking, now=None):
    now = now or timezone.now()
    return (
        booking.status == Booking.Status.CONFIRMED
        and booking.starts_at <= now <= booking.starts_at + timedelta(hours=NoShowReport.REPORT_WINDOW_HOURS)
        and not hasattr(booking, "no_show_report")
    )


def report_therapist_no_show(booking_id, user, note=""):
    """Student reports a missed session: booking becomes therapist_no_show, any payment is refunded in full."""
    with transaction.atomic():
        booking = (
            Booking.objects.select_for_update()
            .select_related("therapist__user", "student")
            .filter(pk=booking_id, student__user=user)
            .first()
        )
        if booking is None:
            raise NoShowError("Appointment not found.", 404)
        if NoShowReport.objects.filter(booking=booking).exists():
            raise NoShowError("You already reported this session.", 409)
        now = timezone.now()
        if booking.status != Booking.Status.CONFIRMED:
            raise NoShowError("Only a confirmed session can be reported as missed.")
        if booking.starts_at > now:
            raise NoShowError("This session has not started yet.")
        if now > booking.starts_at + timedelta(hours=NoShowReport.REPORT_WINDOW_HOURS):
            raise NoShowError("Missed sessions can only be reported within 24 hours.")

        booking.transition(Booking.Status.THERAPIST_NO_SHOW, by_user=user, reason="Reported by the student.")
        report = NoShowReport.objects.create(booking=booking, reported_by=user, note=(note or "").strip()[:1000])
        request_refund_if_paid(booking=booking, reason="Counsellor did not attend.")
        Notification.objects.create(
            user=booking.therapist.user,
            type="no_show_reported",
            body="A student reported that a session was missed. An admin will review it.",
        )
    return report


def review_report(report_id, admin_user, decision, admin_note=""):
    if decision not in (NoShowReport.Status.UPHELD, NoShowReport.Status.DISMISSED):
        raise NoShowError("Decision must be upheld or dismissed.")
    with transaction.atomic():
        report = NoShowReport.objects.select_for_update().select_related("booking__student__user").filter(pk=report_id).first()
        if report is None:
            raise NoShowError("Report not found.", 404)
        if report.status != NoShowReport.Status.PENDING:
            raise NoShowError("This report was already reviewed.", 409)
        report.status = decision
        report.reviewed_by = admin_user
        report.reviewed_at = timezone.now()
        report.admin_note = (admin_note or "").strip()[:500]
        report.save(update_fields=["status", "reviewed_by", "reviewed_at", "admin_note"])
        Notification.objects.create(
            user=report.booking.student.user,
            type="no_show_reviewed",
            body="Your missed-session report was reviewed and accepted." if decision == NoShowReport.Status.UPHELD
            else "Your missed-session report was reviewed. Your refund stays as it was sent.",
        )
    return report

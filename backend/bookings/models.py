import uuid
from django.db import models, transaction
from django.utils import timezone
from django.db.models import Q
from encrypted_fields.fields import EncryptedTextField

class Booking(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        CONFIRMED = "confirmed", "Confirmed"
        DECLINED = "declined", "Declined"
        EXPIRED = "expired", "Expired"
        COMPLETED = "completed", "Completed"
        CANCELLED_BY_STUDENT = "cancelled_by_student", "Cancelled by Student"
        CANCELLED_BY_THERAPIST = "cancelled_by_therapist", "Cancelled by Therapist"
        STUDENT_NO_SHOW = "student_no_show", "Student No Show"
        THERAPIST_NO_SHOW = "therapist_no_show", "Therapist No Show"

    FREE_CANCELLATION_HOURS = 24

    ALLOWED = {
        "requested": {"confirmed", "declined", "expired", "cancelled_by_student"},
        "confirmed": {"completed", "cancelled_by_student", "cancelled_by_therapist", "student_no_show", "therapist_no_show"},
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.PROTECT, related_name="bookings")
    therapist = models.ForeignKey("counsellors.TherapistProfile", on_delete=models.PROTECT, related_name="bookings")
    slot = models.ForeignKey("counsellors.AvailabilitySlot", on_delete=models.PROTECT, related_name="bookings")
    
    starts_at = models.DateTimeField()
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.REQUESTED)
    
    fee_kes_snapshot = models.PositiveIntegerField(default=0)
    is_priority = models.BooleanField(default=False)
    
    requested_at = models.DateTimeField(default=timezone.now)
    confirm_by = models.DateTimeField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['slot'],
                condition=Q(status__in=['requested', 'confirmed']),
                name='unique_active_booking_per_slot'
            )
        ]

    def transition(self, to_status, by_user=None, reason=""):
        if to_status not in self.ALLOWED.get(self.status, set()):
            raise ValueError(f"Cannot move from {self.status} to {to_status}")

        if to_status == "confirmed" and self.confirm_by <= timezone.now():
            raise ValueError("This booking request has expired. Please ask the student to book again.")

        if to_status == "completed" and self.starts_at > timezone.now():
            raise ValueError("You can only mark a session completed once it has started.")

        with transaction.atomic():
            BookingStatusHistory.objects.create(
                booking=self, 
                from_status=self.status, 
                to_status=to_status,
                changed_by=by_user, 
                reason=reason
            )
            self.status = to_status
            if to_status == "confirmed":
                self.confirmed_at = timezone.now()
            if to_status == "completed":
                self.completed_at = timezone.now()
            self.save()

            if to_status == "completed":
                from payments.services import queue_payout_for_booking
                queue_payout_for_booking(self.pk)

            self.notify_status_change(to_status)

            if to_status in {
                "declined",
                "expired",
                "cancelled_by_student",
                "cancelled_by_therapist",
                "student_no_show",
                "therapist_no_show",
            }:
                self.release_slot()

    def _when(self):
        local = timezone.localtime(self.starts_at)
        return local.strftime("%a %d %b at %H:%M")

    def notify_status_change(self, to_status):
        """Tell the other person about a booking change (in the app and by email)."""
        from notifications.models import Notification

        when = self._when()
        student_user = self.student.user
        therapist_user = self.therapist.user
        messages = {
            "confirmed": (student_user, "booking_confirmed", f"Your session on {when} is confirmed."),
            "declined": (student_user, "booking_declined", f"Your session request for {when} was declined. Please pick another time."),
            "expired": (student_user, "booking_expired", f"Your session request for {when} was not answered in time and has expired."),
            "cancelled_by_therapist": (student_user, "booking_cancelled", f"Your session on {when} was cancelled by the counsellor."),
            "cancelled_by_student": (therapist_user, "booking_cancelled", f"A student cancelled the session on {when}."),
        }
        item = messages.get(to_status)
        if item:
            user, kind, body = item
            Notification.objects.create(user=user, type=kind, body=body)

    def release_slot(self):
        """Make the booking's time available again after a non-completed outcome."""
        from counsellors.models import AvailabilitySlot

        slot = self.slot
        if slot.status == AvailabilitySlot.Status.REMOVED:
            return
        slot.status = (
            AvailabilitySlot.Status.OPEN
            if self.starts_at > timezone.now()
            else AvailabilitySlot.Status.REMOVED
        )
        slot.save(update_fields=["status"])


def expire_stale_bookings():
    """Expire requests that passed their confirmation deadline and reopen their slots."""
    stale = Booking.objects.filter(
        status=Booking.Status.REQUESTED,
        confirm_by__lte=timezone.now(),
    ).select_related("slot")
    for booking in stale:
        try:
            booking.transition(Booking.Status.EXPIRED, reason="Confirmation deadline passed.")
            from payments.services import request_refund_if_paid
            request_refund_if_paid(booking=booking, reason="Booking request expired before confirmation.")
        except ValueError:
            continue

class BookingStatusHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="status_history")
    from_status = models.CharField(max_length=30)
    to_status = models.CharField(max_length=30)
    changed_by = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True)
    changed_at = models.DateTimeField(default=timezone.now)
    reason = models.TextField(blank=True)

    class Meta:
        verbose_name_plural = "Booking status histories"

class NoShowReport(models.Model):
    """A student says their counsellor did not show up. The refund goes out straight away; an admin reviews it."""

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for review"
        UPHELD = "upheld", "Upheld"
        DISMISSED = "dismissed", "Dismissed"

    REPORT_WINDOW_HOURS = 24

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    booking = models.OneToOneField(Booking, on_delete=models.PROTECT, related_name="no_show_report")
    reported_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")
    note = EncryptedTextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(default=timezone.now)
    reviewed_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    admin_note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]

"""Email copies of in-app notifications.

Every Notification row is also emailed to its owner. Bodies are written without
health details (see Notification.body), so they are safe to send. Sending can
never break the action that caused it.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

SUBJECTS = {
    "new_message": "You have a new message",
    "booking_requested": "New session request",
    "booking_confirmed": "Your session is confirmed",
    "booking_declined": "Your session request was declined",
    "booking_expired": "Your session request expired",
    "booking_cancelled": "A session was cancelled",
    "crisis_alert": "Urgent: action needed",
    "booking_paid": "A student has paid for a session",
    "payment_received": "Your payment has been confirmed",
    "refund_requested": "Your refund is on its way",
    "refund_sent": "Your refund has been sent",
    "payout_sent": "You have been paid",
    "no_show_reported": "A session was reported as missed",
}
# Chat messages are emailed at most once per hour per person, so a busy chat is not a flood.
MESSAGE_EMAIL_GAP = timedelta(hours=1)


def _should_send(notification):
    if not notification.user.email or not notification.user.is_active:
        return False
    if notification.type == "new_message":
        from .models import Notification

        recent = Notification.objects.filter(
            user=notification.user,
            type="new_message",
            created_at__gte=timezone.now() - MESSAGE_EMAIL_GAP,
            created_at__lt=notification.created_at,
            read_at__isnull=True,
        ).exclude(pk=notification.pk)
        if recent.exists():
            return False
    return True


def send_notification_email(notification):
    try:
        if not _should_send(notification):
            return
        subject = "Begani: " + SUBJECTS.get(notification.type, "New notification")
        message = f"{notification.body}\n\nOpen Begani: {settings.FRONTEND_URL}\n\nShare the load."
        send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [notification.user.email], fail_silently=False)
    except Exception:
        logger.exception("Could not email notification %s", notification.pk)


def on_notification_created(sender, instance, created, **kwargs):
    if created:
        transaction.on_commit(lambda: send_notification_email(instance))

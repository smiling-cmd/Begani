"""Scheduled housekeeping. Every job is safe to run again and again (idempotent)."""
import logging
from datetime import timedelta

from django.db.models import Max
from django.db.models.functions import Coalesce
from django.utils import timezone

logger = logging.getLogger(__name__)

TUA_RETENTION_DAYS = 90
CHAT_RETENTION_DAYS = 365
AUDIT_RETENTION_DAYS = 730


def escalate_priority_requests(now):
    from tua.escalation import escalate_overdue_requests
    return escalate_overdue_requests(now)


def expire_booking_requests(now):
    """Requests the counsellor never answered within 48 hours expire and the slot reopens."""
    from bookings.models import Booking, expire_stale_bookings
    before = Booking.objects.filter(status=Booking.Status.EXPIRED).count()
    expire_stale_bookings()
    return {"expired": Booking.objects.filter(status=Booking.Status.EXPIRED).count() - before}


def expire_activity_holds(now):
    from activities.models import ActivityRegistration
    from payments.services import expire_unpaid_registrations
    before = ActivityRegistration.objects.filter(status=ActivityRegistration.Status.CANCELLED).count()
    expire_unpaid_registrations()
    return {"released": ActivityRegistration.objects.filter(status=ActivityRegistration.Status.CANCELLED).count() - before}


def send_payouts(now):
    from payments import services
    if not services.auto_payouts_active():
        return {"started": 0, "skipped": "automatic payouts are off or paused"}
    return {"started": len(services.run_auto_payouts())}


def purge_tua_conversations(now):
    """Unsaved Tua conversations are deleted after 90 days of silence."""
    from tua.models import TuaConversation
    cutoff = now - timedelta(days=TUA_RETENTION_DAYS)
    deleted, _ = TuaConversation.objects.filter(saved=False, last_message_at__lt=cutoff).delete()
    return {"deleted_rows": deleted}


def purge_old_chats(now):
    """Counsellor chats are deleted 12 months after their last message."""
    from messaging.models import ChatThread
    cutoff = now - timedelta(days=CHAT_RETENTION_DAYS)
    old = ChatThread.objects.annotate(last=Coalesce(Max("messages__sent_at"), "created_at")).filter(last__lt=cutoff)
    ids = list(old.values_list("pk", flat=True))
    deleted, _ = ChatThread.objects.filter(pk__in=ids).delete()
    return {"threads": len(ids), "deleted_rows": deleted}


def purge_old_audit_logs(now):
    """Audit logs are kept for 2 years. Financial records are never touched here."""
    from administration.models import AuditLog
    deleted, _ = AuditLog.objects.filter(created_at__lt=now - timedelta(days=AUDIT_RETENTION_DAYS)).delete()
    return {"deleted_rows": deleted}


# Order matters a little: time-critical jobs first, purges last.
JOBS = (
    ("priority_requests", escalate_priority_requests),
    ("booking_requests", expire_booking_requests),
    ("activity_holds", expire_activity_holds),
    ("payouts", send_payouts),
    ("tua_purge", purge_tua_conversations),
    ("chat_purge", purge_old_chats),
    ("audit_purge", purge_old_audit_logs),
)


def run_all(now=None, only=None):
    """Run every job, one failing never stops the rest. Returns {name: result or {'error': ...}}."""
    now = now or timezone.now()
    results = {}
    for name, job in JOBS:
        if only and name not in only:
            continue
        try:
            results[name] = job(now)
        except Exception as exc:  # keep going: one broken job must not stop the others
            logger.exception("Scheduled job %s failed", name)
            results[name] = {"error": str(exc)}
    return results

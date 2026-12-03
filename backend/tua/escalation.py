"""Urgent requests: if a counsellor does not respond within 15 minutes, pass it to the next one."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from counsellors.models import TherapistProfile
from messaging.models import ChatThread
from notifications.models import Notification

from .models import PriorityRequest

RESPONSE_WINDOW = timedelta(minutes=15)


def next_provider(priority_request):
    """The next approved counsellor of the same kind who has not been offered this request yet."""
    student = priority_request.student
    tried = list(priority_request.tried_therapists.values_list("pk", flat=True))
    candidates = TherapistProfile.objects.filter(
        status=TherapistProfile.Status.APPROVED,
        user__is_active=True,
        type=priority_request.provider_type,
    ).exclude(pk__in=tried)
    if priority_request.therapist_id:
        candidates = candidates.exclude(pk=priority_request.therapist_id)
    if student.class_group_id:
        same_class = candidates.filter(teaching_assignments__class_group_id=student.class_group_id)
        found = same_class.order_by("display_name").first()
        if found:
            return found
    return candidates.order_by("display_name").first()


def _escalate_one(request_id, now):
    with transaction.atomic():
        pr = (
            PriorityRequest.objects.select_for_update()
            .select_related("student__user", "therapist")
            .filter(pk=request_id, status=PriorityRequest.Status.REQUESTED, respond_by__lte=now)
            .first()
        )
        if pr is None:  # accepted or already moved on by someone else
            return None
        if pr.therapist_id:
            pr.tried_therapists.add(pr.therapist_id)
        nxt = next_provider(pr)
        if nxt is None:
            pr.status = PriorityRequest.Status.EXPIRED
            pr.save(update_fields=["status"])
            Notification.objects.create(
                user=pr.student.user,
                type="priority_expired",
                body="No counsellor could take your urgent request right now. Please try again or use Emergency Help.",
            )
            return "expired"
        previous = pr.therapist
        pr.therapist = nxt
        pr.respond_by = now + RESPONSE_WINDOW
        pr.save(update_fields=["therapist", "respond_by"])
        ChatThread.objects.get_or_create(student=pr.student, therapist=nxt, defaults={"intro_limit": None})
        Notification.objects.create(
            user=nxt.user,
            type="priority_request",
            body="A student sent a priority request. Please review it promptly.",
        )
        Notification.objects.create(
            user=pr.student.user,
            type="priority_moved",
            body=f"{previous.display_name if previous else 'The first counsellor'} did not reply in time, so your urgent request went to {nxt.display_name}.",
        )
        return "moved"


def escalate_overdue_requests(now=None):
    """Move every overdue request to the next provider. Safe to run as often as you like."""
    now = now or timezone.now()
    ids = list(
        PriorityRequest.objects.filter(status=PriorityRequest.Status.REQUESTED, respond_by__lte=now)
        .values_list("pk", flat=True)
    )
    moved = expired = 0
    for request_id in ids:
        outcome = _escalate_one(request_id, now)
        moved += outcome == "moved"
        expired += outcome == "expired"
    return {"moved": moved, "expired": expired}

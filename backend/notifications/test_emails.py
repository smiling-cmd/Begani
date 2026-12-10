from django.core import mail
from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import User
from administration.models import AuditLog
from bookings.models import Booking
from counsellors.models import AvailabilitySlot
from payments.test_payments import PaymentTestBase
from resources.models import Resource, ResourceCategory

from .models import Notification


class BookingEmailTests(PaymentTestBase):
    def setUp(self):
        super().setUp()
        User.objects.filter(pk__in=[self.user.pk, self.therapist.user_id]).update(is_active=True)
        self.user.refresh_from_db()
        self.therapist = type(self.therapist).objects.get(pk=self.therapist.pk)

    def test_inactive_accounts_get_no_email(self):
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.user.refresh_from_db()
        with self.captureOnCommitCallbacks(execute=True):
            Notification.objects.create(user=self.user, type="new_message", body="x")
        self.assertEqual(len(mail.outbox), 0)

    def test_requesting_a_session_emails_the_counsellor(self):
        from datetime import timedelta
        from django.utils import timezone

        starts = timezone.now() + timedelta(days=3)
        slot = AvailabilitySlot.objects.create(therapist=self.therapist, starts_at=starts, ends_at=starts + timedelta(minutes=50))
        with self.captureOnCommitCallbacks(execute=True):
            res = self.client.post("/api/bookings/create/", {"slot_id": str(slot.id)}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertTrue(Notification.objects.filter(user=self.therapist.user, type="booking_requested").exists())
        self.assertEqual([m.to for m in mail.outbox], [["pay-t@example.com"]])
        self.assertIn("New session request", mail.outbox[0].subject)

    def test_confirm_and_decline_email_the_student(self):
        for to_status, kind in ((Booking.Status.CONFIRMED, "booking_confirmed"), (Booking.Status.DECLINED, "booking_declined")):
            b = self.booking(Booking.Status.REQUESTED)
            mail.outbox.clear()
            with self.captureOnCommitCallbacks(execute=True):
                b.transition(to_status, by_user=self.therapist.user)
            self.assertTrue(Notification.objects.filter(user=self.user, type=kind).exists())
            self.assertEqual(mail.outbox[0].to, [self.user.email])

    def test_student_cancel_emails_the_counsellor(self):
        b = self.booking(Booking.Status.CONFIRMED)
        with self.captureOnCommitCallbacks(execute=True):
            b.transition(Booking.Status.CANCELLED_BY_STUDENT, by_user=self.user)
        self.assertEqual(mail.outbox[0].to, ["pay-t@example.com"])

    def test_message_emails_are_limited_to_one_an_hour(self):
        with self.captureOnCommitCallbacks(execute=True):
            Notification.objects.create(user=self.user, type="new_message", body="You have a new message in your Begani chat.")
            Notification.objects.create(user=self.user, type="new_message", body="You have a new message in your Begani chat.")
        self.assertEqual(len(mail.outbox), 1)

    def test_email_failure_never_breaks_the_action(self):
        b = self.booking(Booking.Status.REQUESTED)
        with override_settings(EMAIL_BACKEND="notifications.test_emails.BrokenBackend"):
            with self.captureOnCommitCallbacks(execute=True):
                b.transition(Booking.Status.CONFIRMED, by_user=self.therapist.user)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.CONFIRMED)


from django.core.mail.backends.base import BaseEmailBackend


class BrokenBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        raise RuntimeError("smtp down")


class ResourceAuditTests(PaymentTestBase):
    def test_every_resource_admin_action_is_logged(self):
        from django.utils import timezone

        admin = User.objects.create_user(email="adm2@example.com", password="x", role=User.Role.ADMIN, is_active=True)
        c = APIClient()
        c.force_authenticate(admin)
        cat = ResourceCategory.objects.create(slug="sleep", name="Sleep")
        res = Resource.objects.create(category=cat, type="article", title="T", body="B", status=Resource.Status.PUBLISHED, published_at=timezone.now())
        url = f"/api/resources/admin/{res.id}/"
        c.patch(url, {"title": "T2"}, format="json")
        c.post(f"{url}unpublish/")
        c.post(f"{url}publish/")
        c.delete(url)
        actions = set(AuditLog.objects.filter(object_type="resource").values_list("action", flat=True))
        self.assertEqual(actions, {"resource_updated", "resource_unpublished", "resource_published", "resource_deleted"})

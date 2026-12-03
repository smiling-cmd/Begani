from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from administration.models import AuditLog
from counsellors.models import AvailabilitySlot
from notifications.models import Notification
from payments.models import Payment, Payout, Refund
from payments.test_paystack import PaymentTestBase, make_student

from .models import Booking, NoShowReport


class NoShowTests(PaymentTestBase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user(email="adm@example.com", password="x", role=User.Role.ADMIN, is_active=True)

    def past_booking(self, hours_ago=2, status=Booking.Status.CONFIRMED, paid=True):
        b = self.booking(status)
        starts = timezone.now() - timedelta(hours=hours_ago)
        Booking.objects.filter(pk=b.pk).update(starts_at=starts)
        AvailabilitySlot.objects.filter(pk=b.slot_id).update(starts_at=starts, ends_at=starts + timedelta(minutes=50))
        b.refresh_from_db()
        if paid:
            Payment.objects.create(booking=b, amount=1000, status=Payment.Status.SUCCEEDED, reference=f"ref{hours_ago}{status}")
            Payout.objects.create(booking=b, gross_kes=1000, commission_rate_percent=10)
        return b

    def report(self, b, note="Waited 20 minutes"):
        return self.client.post(f"/api/bookings/{b.id}/report-no-show/", {"note": note}, format="json")

    def test_report_marks_no_show_refunds_in_full_and_drops_payout(self):
        b = self.past_booking()
        res = self.report(b)
        self.assertEqual(res.status_code, 201, res.data)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.THERAPIST_NO_SHOW)
        self.assertEqual(Refund.objects.get().amount, 1000)
        self.assertFalse(Payout.objects.exists())
        report = NoShowReport.objects.get()
        self.assertEqual(report.status, NoShowReport.Status.PENDING)
        self.assertEqual(report.note, "Waited 20 minutes")
        self.assertEqual(res.data["no_show_report_status"], "pending")
        self.assertTrue(Notification.objects.filter(user=self.therapist.user, type="no_show_reported").exists())

    def test_unpaid_session_can_be_reported_without_refund(self):
        b = self.past_booking(paid=False)
        self.assertEqual(self.report(b).status_code, 201)
        self.assertFalse(Refund.objects.exists())

    def test_cannot_report_twice(self):
        b = self.past_booking()
        self.report(b)
        self.assertEqual(self.report(b).status_code, 409)
        self.assertEqual(Refund.objects.count(), 1)

    def test_window_is_24_hours_after_start(self):
        self.assertEqual(self.report(self.past_booking(hours_ago=23)).status_code, 201)
        late = self.past_booking(hours_ago=25)
        res = self.report(late)
        self.assertEqual(res.status_code, 400)
        late.refresh_from_db()
        self.assertEqual(late.status, Booking.Status.CONFIRMED)
        self.assertFalse(Refund.objects.filter(booking=late).exists())

    def test_cannot_report_a_session_that_has_not_started(self):
        b = self.booking()
        self.assertEqual(self.report(b).status_code, 400)

    def test_cannot_report_completed_or_cancelled_sessions(self):
        for status in (Booking.Status.COMPLETED, Booking.Status.CANCELLED_BY_STUDENT, Booking.Status.REQUESTED):
            b = self.past_booking(status=status, paid=False)
            self.assertEqual(self.report(b).status_code, 400, status)

    def test_cannot_report_someone_elses_booking(self):
        b = self.past_booking()
        other, _ = make_student("other@example.com")
        self.client.force_authenticate(other)
        self.assertEqual(self.report(b).status_code, 404)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.CONFIRMED)

    def test_appointment_list_tells_the_student_when_reporting_is_possible(self):
        b = self.past_booking()
        rows = self.client.get("/api/bookings/appointments/").data
        row = next(r for r in rows if r["id"] == str(b.id))
        self.assertTrue(row["can_report_no_show"])
        self.report(b)
        row = next(r for r in self.client.get("/api/bookings/appointments/").data if r["id"] == str(b.id))
        self.assertFalse(row["can_report_no_show"])
        self.assertEqual(row["no_show_report_status"], "pending")

    def test_admin_queue_lists_pending_first_and_hides_student_identity(self):
        a, b = self.past_booking(hours_ago=3), self.past_booking(hours_ago=4)
        self.report(a)
        self.report(b)
        report_b = NoShowReport.objects.get(booking=b)
        self.client.force_authenticate(self.admin)
        self.client.post(f"/api/bookings/admin/no-shows/{report_b.id}/review/", {"decision": "upheld"}, format="json")
        rows = self.client.get("/api/bookings/admin/no-shows/").data
        self.assertEqual([r["status"] for r in rows], ["pending", "upheld"])
        self.assertEqual(rows[0]["student_alias"], self.student.alias)
        self.assertEqual(rows[0]["refund_status"], "pending")
        self.assertEqual(rows[0]["therapist_no_shows_total"], 2)
        self.assertNotIn("email", str(rows[0]))
        only = self.client.get("/api/bookings/admin/no-shows/?status=upheld").data
        self.assertEqual(len(only), 1)

    def test_review_upheld_or_dismissed_once_and_audited(self):
        b = self.past_booking()
        self.report(b)
        report = NoShowReport.objects.get()
        self.client.force_authenticate(self.admin)
        url = f"/api/bookings/admin/no-shows/{report.id}/review/"
        self.assertEqual(self.client.post(url, {"decision": "maybe"}, format="json").status_code, 400)
        res = self.client.post(url, {"decision": "dismissed", "admin_note": "Therapist logs show attendance"}, format="json")
        self.assertEqual(res.status_code, 200)
        report.refresh_from_db()
        self.assertEqual(report.status, NoShowReport.Status.DISMISSED)
        self.assertEqual(report.reviewed_by, self.admin)
        self.assertEqual(self.client.post(url, {"decision": "upheld"}, format="json").status_code, 409)
        self.assertTrue(AuditLog.objects.filter(action="no_show_dismissed", actor=self.admin).exists())
        self.assertTrue(Notification.objects.filter(user=self.user, type="no_show_reviewed").exists())
        self.assertEqual(Refund.objects.count(), 1)  # a dismissal never takes the refund back or sends a second one

    def test_only_admins_can_see_or_review(self):
        b = self.past_booking()
        self.report(b)
        report = NoShowReport.objects.get()
        self.assertEqual(self.client.get("/api/bookings/admin/no-shows/").status_code, 403)
        self.assertEqual(self.client.post(f"/api/bookings/admin/no-shows/{report.id}/review/", {"decision": "upheld"}, format="json").status_code, 403)
        self.assertEqual(APIClient().get("/api/bookings/admin/no-shows/").status_code, 401)


class LateCancellationTests(PaymentTestBase):
    def paid_booking(self, hours_ahead):
        b = self.booking()
        starts = timezone.now() + timedelta(hours=hours_ahead)
        Booking.objects.filter(pk=b.pk).update(starts_at=starts)
        AvailabilitySlot.objects.filter(pk=b.slot_id).update(starts_at=starts, ends_at=starts + timedelta(minutes=50))
        Payment.objects.create(booking=b, amount=1000, status=Payment.Status.SUCCEEDED, reference=f"late{hours_ahead}")
        Payout.objects.create(booking=b, gross_kes=1000, commission_rate_percent=10)
        return b

    def cancel(self, b):
        return self.client.post(f"/api/bookings/{b.id}/cancel/", {}, format="json")

    def test_24_hours_or_more_ahead_is_refunded_in_full(self):
        b = self.paid_booking(25)
        self.assertEqual(self.cancel(b).status_code, 200)
        self.assertEqual(Refund.objects.get().amount, 1000)
        self.assertFalse(Payout.objects.exists())

    def test_under_24_hours_gets_no_refund_and_counsellor_is_still_paid(self):
        b = self.paid_booking(23)
        self.assertEqual(self.cancel(b).status_code, 200)
        self.assertFalse(Refund.objects.exists())
        self.assertTrue(Payout.objects.filter(booking=b).exists())

    def test_late_cancel_payout_is_sent_once_counsellor_has_a_number(self):
        from unittest import mock
        from payments import paystack, services
        from payments.models import TherapistPayoutAccount
        b = self.paid_booking(2)
        TherapistPayoutAccount.objects.create(therapist=self.therapist, phone="254712345678", account_name="T")
        with mock.patch.object(paystack, "create_recipient", return_value="RCP"), \
                mock.patch.object(paystack, "initiate_transfer", return_value={"status": "pending", "transfer_code": "TRF"}), \
                self.settings(PAYSTACK_SECRET_KEY="sk_test_dummy"), self.captureOnCommitCallbacks(execute=True):
            self.cancel(b)
        payout = Payout.objects.get(booking=b)
        self.assertEqual(payout.status, Payout.Status.PROCESSING)
        self.assertFalse(Refund.objects.exists())

    def test_unconfirmed_request_cancelled_late_is_still_free_to_cancel(self):
        b = self.booking(Booking.Status.REQUESTED)
        Booking.objects.filter(pk=b.pk).update(starts_at=timezone.now() + timedelta(hours=3))
        self.assertEqual(self.cancel(b).status_code, 200)

    def test_late_cancelled_session_shows_in_therapist_earnings(self):
        b = self.paid_booking(3)
        self.cancel(b)
        self.client.force_authenticate(self.therapist.user)
        data = self.client.get("/api/payments/earnings/").data
        self.assertEqual(len(data["items"]) if "items" in data else len(data.get("sessions", [])), 1, data)

from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from accounts.models import StudentProfile, User
from administration import jobs
from administration.models import AuditLog
from counsellors.models import TherapistProfile
from messaging.models import ChatMessage, ChatThread
from tua.models import TuaConversation


class JobTests(TestCase):
    def setUp(self):
        self.student_user = User.objects.create_user(email="s@example.com", password="x", role=User.Role.STUDENT, is_active=True)
        self.student = StudentProfile.objects.create(user=self.student_user, alias="s")
        t_user = User.objects.create_user(email="t@example.com", password="x", role=User.Role.THERAPIST, is_active=True)
        self.therapist = TherapistProfile.objects.create(
            user=t_user, type=TherapistProfile.Type.SCHOOL, category=TherapistProfile.Category.COUNSELLOR,
            display_name="T", format=TherapistProfile.Format.ONLINE, status=TherapistProfile.Status.APPROVED,
        )
        self.now = timezone.now()

    def thread_with_message(self, days_ago, therapist=None):
        thread = ChatThread.objects.create(student=self.student, therapist=therapist or self.therapist)
        ChatMessage.objects.create(thread=thread, sender=self.student_user, body="hi", sent_at=self.now - timedelta(days=days_ago))
        return thread

    def test_chats_deleted_12_months_after_last_message_only(self):
        old = self.thread_with_message(366)
        # an old thread that got a recent message must survive
        other_user = User.objects.create_user(email="t2@example.com", password="x", role=User.Role.THERAPIST, is_active=True)
        other = TherapistProfile.objects.create(
            user=other_user, type=TherapistProfile.Type.PRIVATE, category=TherapistProfile.Category.COUNSELLOR,
            display_name="T2", format=TherapistProfile.Format.ONLINE, status=TherapistProfile.Status.APPROVED,
        )
        recent = self.thread_with_message(10, therapist=other)
        ChatThread.objects.filter(pk=recent.pk).update(created_at=self.now - timedelta(days=800))
        self.assertEqual(jobs.purge_old_chats(self.now)["threads"], 1)
        self.assertFalse(ChatThread.objects.filter(pk=old.pk).exists())
        self.assertFalse(ChatMessage.objects.filter(thread_id=old.pk).exists())
        self.assertTrue(ChatThread.objects.filter(pk=recent.pk).exists())
        self.assertEqual(jobs.purge_old_chats(self.now)["threads"], 0)

    def test_empty_new_thread_is_kept(self):
        thread = ChatThread.objects.create(student=self.student, therapist=self.therapist)
        jobs.purge_old_chats(self.now)
        self.assertTrue(ChatThread.objects.filter(pk=thread.pk).exists())

    def test_audit_logs_kept_two_years(self):
        old = AuditLog.objects.create(actor=None, action="a", object_type="x", object_id="1")
        new = AuditLog.objects.create(actor=None, action="b", object_type="x", object_id="2")
        AuditLog.objects.filter(pk=old.pk).update(created_at=self.now - timedelta(days=731))
        AuditLog.objects.filter(pk=new.pk).update(created_at=self.now - timedelta(days=729))
        jobs.purge_old_audit_logs(self.now)
        self.assertEqual(list(AuditLog.objects.values_list("pk", flat=True)), [new.pk])

    def test_unsaved_tua_deleted_after_90_days_saved_kept(self):
        def convo(saved, days):
            c = TuaConversation.objects.create(student=self.student, saved=saved)
            TuaConversation.objects.filter(pk=c.pk).update(last_message_at=self.now - timedelta(days=days))
            return c
        gone, kept_saved, kept_recent = convo(False, 91), convo(True, 400), convo(False, 89)
        jobs.purge_tua_conversations(self.now)
        self.assertFalse(TuaConversation.objects.filter(pk=gone.pk).exists())
        self.assertTrue(TuaConversation.objects.filter(pk=kept_saved.pk).exists())
        self.assertTrue(TuaConversation.objects.filter(pk=kept_recent.pk).exists())

    def test_payouts_job_skips_when_off_and_runs_when_on(self):
        with mock.patch("payments.services.auto_payouts_active", return_value=False):
            self.assertEqual(jobs.send_payouts(self.now)["started"], 0)
        with mock.patch("payments.services.auto_payouts_active", return_value=True), \
                mock.patch("payments.services.run_auto_payouts", return_value=[1, 2]):
            self.assertEqual(jobs.send_payouts(self.now), {"started": 2})

    def test_one_failing_job_does_not_stop_the_others(self):
        with mock.patch.object(jobs, "JOBS", (("boom", lambda now: 1 / 0), ("audit_purge", jobs.purge_old_audit_logs))):
            results = jobs.run_all(self.now)
        self.assertIn("error", results["boom"])
        self.assertIn("deleted_rows", results["audit_purge"])

    def test_command_runs_twice_without_changing_anything_the_second_time(self):
        self.thread_with_message(400)
        out = StringIO()
        call_command("run_scheduled_jobs", stdout=out)
        self.assertEqual(ChatThread.objects.count(), 0)
        call_command("run_scheduled_jobs", stdout=out)
        self.assertIn("chat_purge: {'threads': 0", out.getvalue())

    def test_command_fails_loudly_when_a_job_fails(self):
        with mock.patch.object(jobs, "JOBS", (("boom", lambda now: 1 / 0),)):
            with self.assertRaises(CommandError):
                call_command("run_scheduled_jobs", stdout=StringIO())

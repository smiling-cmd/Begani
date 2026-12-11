import json

from rest_framework.test import APITestCase

from accounts.models import StudentProfile, User
from counsellors.models import TherapistProfile
from .models import ChatMessage, ChatThread


class ChatStatusTests(APITestCase):
    def setUp(self):
        self.student_user = User.objects.create_user(email="cs-s@example.com", password="x", role=User.Role.STUDENT, is_active=True)
        self.student = StudentProfile.objects.create(user=self.student_user, alias="cs-student")
        self.therapist_user = User.objects.create_user(email="cs-t@example.com", password="x", role=User.Role.THERAPIST, is_active=True)
        self.therapist = TherapistProfile.objects.create(
            user=self.therapist_user,
            type=TherapistProfile.Type.PRIVATE,
            category=TherapistProfile.Category.COUNSELLOR,
            display_name="Dr. Status",
            format=TherapistProfile.Format.ONLINE,
            fee_kes=500,
            status=TherapistProfile.Status.APPROVED,
        )
        self.thread = ChatThread.objects.create(student=self.student, therapist=self.therapist, intro_limit=10)
        self.client.force_authenticate(user=self.student_user)

    def detail(self):
        return json.loads(self.client.get(f"/api/messaging/{self.thread.id}/").content)

    def test_counts_down_free_messages(self):
        for i in range(3):
            ChatMessage.objects.create(thread=self.thread, sender=self.student_user, body=f"hi {i}", kind=ChatMessage.Kind.TEXT)
        data = self.detail()
        self.assertFalse(data["chat_locked"])
        self.assertEqual(data["free_messages_left"], 7)
        self.assertEqual(data["free_messages_total"], 10)

    def test_locks_with_free_limit_reason_after_ten(self):
        for i in range(10):
            ChatMessage.objects.create(thread=self.thread, sender=self.student_user, body=f"hi {i}", kind=ChatMessage.Kind.TEXT)
        data = self.detail()
        self.assertTrue(data["chat_locked"])
        self.assertEqual(data["lock_reason"], "free_limit")
        self.assertEqual(data["free_messages_left"], 0)

    def test_school_counsellor_has_no_limit(self):
        self.thread.intro_limit = None
        self.thread.save()
        data = self.detail()
        self.assertFalse(data["chat_locked"])
        self.assertIsNone(data["free_messages_left"])

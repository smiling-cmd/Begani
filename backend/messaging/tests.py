import json
from typing import cast

from django.http import HttpResponse
from rest_framework.test import APIClient, APITestCase

from accounts.models import StudentProfile, User
from counsellors.models import TherapistProfile
from notifications.models import Notification
from .models import ChatMessage, ChatThread


class MessagingApiTests(APITestCase):
    api_client: APIClient

    def setUp(self):
        self.student_user = User.objects.create_user(
            email="student@example.com",
            password="test-password",
            role=User.Role.STUDENT,
            is_active=True,
        )
        self.student = StudentProfile.objects.create(user=self.student_user, alias="student-alias")
        self.therapist_user = User.objects.create_user(
            email="therapist@example.com",
            password="test-password",
            role=User.Role.THERAPIST,
            is_active=True,
        )
        self.therapist = TherapistProfile.objects.create(
            user=self.therapist_user,
            type=TherapistProfile.Type.PRIVATE,
            category=TherapistProfile.Category.COUNSELLOR,
            display_name="Dr. Amara",
            format=TherapistProfile.Format.ONLINE,
            fee_kes=500,
            status=TherapistProfile.Status.APPROVED,
        )
        self.other_user = User.objects.create_user(
            email="other@example.com",
            password="test-password",
            role=User.Role.STUDENT,
            is_active=True,
        )
        self.other_student = StudentProfile.objects.create(user=self.other_user, alias="other-alias")
        self.api_client = APIClient()

    def post_json(self, path, payload):
        response = self.api_client.post(path, payload, format="json")
        return cast(HttpResponse, response)

    def get_response(self, path):
        return cast(HttpResponse, self.api_client.get(path))

    def test_start_chat_is_idempotent_for_student_and_approved_therapist(self):
        self.api_client.force_authenticate(user=self.student_user)
        first = self.post_json(
            "/api/messaging/start/",
            {"therapist_id": str(self.therapist.id)},
        )
        second = self.post_json(
            "/api/messaging/start/",
            {"therapist_id": str(self.therapist.id)},
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(json.loads(first.content)["thread_id"], json.loads(second.content)["thread_id"])
        self.assertEqual(ChatThread.objects.count(), 1)
        self.assertEqual(ChatThread.objects.get().intro_limit, 10)

    def test_messages_persist_and_only_thread_participants_can_read_or_send(self):
        thread = ChatThread.objects.create(
            student=self.student,
            therapist=self.therapist,
            intro_limit=None,
        )
        self.api_client.force_authenticate(user=self.student_user)
        sent = self.post_json(
            f"/api/messaging/{thread.id}/send/",
            {"body": "Hello, I would like to talk."},
        )

        self.assertEqual(sent.status_code, 201)
        self.assertEqual(ChatMessage.objects.get(thread=thread).body, "Hello, I would like to talk.")
        notification = Notification.objects.get(user=self.therapist_user)
        self.assertEqual(notification.type, "new_message")
        self.assertNotIn("Hello, I would like to talk.", notification.body)

        self.api_client.force_authenticate(user=self.therapist_user)
        detail = self.get_response(f"/api/messaging/{thread.id}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(json.loads(detail.content)["messages"][0]["body"], "Hello, I would like to talk.")
        reply = self.post_json(
            f"/api/messaging/{thread.id}/send/",
            {"body": "Thanks for reaching out."},
        )
        self.assertEqual(reply.status_code, 201)
        student_notification = Notification.objects.get(user=self.student_user)
        self.assertEqual(student_notification.type, "new_message")
        self.assertNotIn("Thanks for reaching out.", student_notification.body)

        self.api_client.force_authenticate(user=self.other_user)
        self.assertEqual(self.get_response(f"/api/messaging/{thread.id}/").status_code, 404)
        self.assertEqual(
            self.post_json(
                f"/api/messaging/{thread.id}/send/",
                {"body": "This should not be delivered."},
            ).status_code,
            404,
        )
        self.assertEqual(ChatMessage.objects.filter(thread=thread).count(), 2)

    def test_private_chat_intro_limit_blocks_additional_messages(self):
        thread = ChatThread.objects.create(
            student=self.student,
            therapist=self.therapist,
            intro_limit=1,
        )
        self.api_client.force_authenticate(user=self.student_user)

        first = self.post_json(
            f"/api/messaging/{thread.id}/send/",
            {"body": "First message"},
        )
        second = self.post_json(
            f"/api/messaging/{thread.id}/send/",
            {"body": "Second message"},
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 403)
        self.assertEqual(ChatMessage.objects.filter(thread=thread).count(), 1)


class UnreadMessagesTests(APITestCase):
    def setUp(self):
        self.student_user = User.objects.create_user(email="u-s@example.com", password="x", role=User.Role.STUDENT, is_active=True)
        self.student = StudentProfile.objects.create(user=self.student_user, alias="u-student")
        self.therapist_user = User.objects.create_user(email="u-t@example.com", password="x", role=User.Role.THERAPIST, is_active=True)
        self.therapist = TherapistProfile.objects.create(
            user=self.therapist_user, type=TherapistProfile.Type.SCHOOL, category=TherapistProfile.Category.COUNSELLOR,
            display_name="Dr U", format=TherapistProfile.Format.ONLINE, status=TherapistProfile.Status.APPROVED,
        )
        self.thread = ChatThread.objects.create(student=self.student, therapist=self.therapist)

    def say(self, user, body="hi", kind=ChatMessage.Kind.TEXT):
        return ChatMessage.objects.create(thread=self.thread, sender=user, body=body, kind=kind)

    def unread(self, user):
        self.client.force_authenticate(user)
        return self.client.get("/api/messaging/unread/").data

    def test_only_messages_from_the_other_person_count(self):
        self.say(self.therapist_user)
        self.say(self.therapist_user)
        self.say(self.student_user)
        ChatMessage.objects.create(thread=self.thread, sender=None, kind=ChatMessage.Kind.SYSTEM, body="note")
        self.assertEqual(self.unread(self.student_user), {"total": 2, "threads": {str(self.thread.id): 2}})
        self.assertEqual(self.unread(self.therapist_user)["total"], 1)

    def test_nothing_unread_gives_zero(self):
        self.assertEqual(self.unread(self.student_user), {"total": 0, "threads": {}})

    def test_thread_list_carries_unread_count_per_thread(self):
        self.say(self.therapist_user)
        self.client.force_authenticate(self.student_user)
        rows = self.client.get("/api/messaging/threads/").data
        self.assertEqual(rows[0]["unread_count"], 1)
        self.client.force_authenticate(self.therapist_user)
        self.assertEqual(self.client.get("/api/messaging/threads/").data[0]["unread_count"], 0)

    def test_opening_the_chat_marks_their_messages_read_and_not_the_senders_own(self):
        self.say(self.therapist_user)
        mine = self.say(self.student_user)
        self.client.force_authenticate(self.student_user)
        res = self.client.post(f"/api/messaging/{self.thread.id}/read/")
        self.assertEqual(res.data, {"marked": 1})
        self.assertEqual(self.unread(self.student_user)["total"], 0)
        # the therapist still has not read the student's message
        mine.refresh_from_db()
        self.assertIsNone(mine.read_at)
        self.assertEqual(self.unread(self.therapist_user)["total"], 1)
        self.client.force_authenticate(self.student_user)
        self.assertEqual(self.client.post(f"/api/messaging/{self.thread.id}/read/").data, {"marked": 0})

    def test_new_message_after_reading_is_unread_again(self):
        self.say(self.therapist_user)
        self.client.force_authenticate(self.student_user)
        self.client.post(f"/api/messaging/{self.thread.id}/read/")
        self.say(self.therapist_user, "another")
        self.assertEqual(self.unread(self.student_user)["total"], 1)

    def test_cannot_mark_someone_elses_thread_and_login_is_required(self):
        stranger = User.objects.create_user(email="stranger@example.com", password="x", role=User.Role.STUDENT, is_active=True)
        StudentProfile.objects.create(user=stranger, alias="stranger")
        self.say(self.therapist_user)
        self.client.force_authenticate(stranger)
        self.assertEqual(self.client.post(f"/api/messaging/{self.thread.id}/read/").status_code, 404)
        self.assertEqual(self.unread(self.student_user)["total"], 1)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/messaging/unread/").status_code, 401)

    def test_detail_still_works_with_after_filter(self):
        self.say(self.therapist_user)
        self.client.force_authenticate(self.student_user)
        res = self.client.get(f"/api/messaging/{self.thread.id}/", {"after": "2000-01-01T00:00:00Z"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data["messages"]), 1)
        self.assertEqual(res.data["unread_count"], 1)

from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient, APITestCase

from accounts.models import StudentProfile, User
from .models import Activity, ActivityRegistration


def png_upload(filename="activity.png"):
    image = BytesIO()
    Image.new("RGB", (1, 1), color="orange").save(image, format="PNG")
    return SimpleUploadedFile(filename, image.getvalue(), content_type="image/png")


class ActivityListTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="student@example.ac.ke",
            password="test-password",
            role="student",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        Activity.objects.create(
            title="Upcoming activity",
            type=Activity.Type.YOGA,
            starts_at=timezone.now() + timedelta(days=1),
            location_text="Campus hall",
            capacity=12,
            fee_kes=0,
            status=Activity.Status.PUBLISHED,
        )
        Activity.objects.create(
            title="Cancelled activity",
            type=Activity.Type.YOGA,
            starts_at=timezone.now() + timedelta(days=2),
            location_text="Campus hall",
            capacity=12,
            status=Activity.Status.CANCELLED,
        )
        Activity.objects.create(
            title="Past activity",
            type=Activity.Type.YOGA,
            starts_at=timezone.now() - timedelta(days=1),
            location_text="Campus hall",
            capacity=12,
        )

    def test_lists_only_published_upcoming_activities(self):
        response = self.client.get("/api/activities/")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["title"], "Upcoming activity")
        self.assertEqual(data[0]["capacity"], 12)


class ActivityRegistrationTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="joiner@example.ac.ke",
            password="test-password",
            role="student",
        )
        self.student = StudentProfile.objects.create(user=self.user, alias="Joiner")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.activity = Activity.objects.create(
            title="Free yoga",
            type=Activity.Type.YOGA,
            starts_at=timezone.now() + timedelta(days=1),
            location_text="Campus hall",
            capacity=2,
            fee_kes=0,
            status=Activity.Status.PUBLISHED,
        )

    def test_spots_left_drops_when_someone_registers_and_returns_on_cancel(self):
        self.assertEqual(self.client.get("/api/activities/").json()[0]["spots_left"], 2)
        registration = self.client.post(f"/api/activities/{self.activity.id}/register/", {}, format="json").json()
        self.assertEqual(self.client.get("/api/activities/").json()[0]["spots_left"], 1)
        self.client.post(f"/api/activities/registrations/{registration['id']}/cancel/", {}, format="json")
        self.assertEqual(self.client.get("/api/activities/").json()[0]["spots_left"], 2)

    def test_registers_student_and_lists_saved_registration(self):
        response = self.client.post(f"/api/activities/{self.activity.id}/register/", {}, format="json")

        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["activity"], str(self.activity.id))
        self.assertEqual(data["status"], ActivityRegistration.Status.REGISTERED)
        self.assertTrue(
            ActivityRegistration.objects.filter(activity=self.activity, student=self.student).exists()
        )

        registrations = self.client.get("/api/activities/registrations/")
        self.assertEqual(registrations.status_code, 200)
        self.assertEqual(len(registrations.json()), 1)

    def test_duplicate_registration_is_idempotent(self):
        url = f"/api/activities/{self.activity.id}/register/"
        first_response = self.client.post(url, {}, format="json")
        second_response = self.client.post(url, {}, format="json")

        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(ActivityRegistration.objects.filter(activity=self.activity, student=self.student).count(), 1)

    def test_paid_activity_holds_a_place_until_payment(self):
        self.activity.fee_kes = 300
        self.activity.save(update_fields=("fee_kes",))

        response = self.client.post(f"/api/activities/{self.activity.id}/register/", {}, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "pending_payment")

    def test_rejects_registration_when_activity_is_full(self):
        other_user = User.objects.create_user(
            email="other@example.ac.ke",
            password="test-password",
            role="student",
        )
        other_student = StudentProfile.objects.create(user=other_user, alias="Other")
        self.activity.capacity = 1
        self.activity.save(update_fields=("capacity",))
        ActivityRegistration.objects.create(activity=self.activity, student=other_student)

        response = self.client.post(f"/api/activities/{self.activity.id}/register/", {}, format="json")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(ActivityRegistration.objects.filter(activity=self.activity).count(), 1)


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class AdminActivityCreateTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="activity-admin@example.com",
            password="test-password",
            role=User.Role.ADMIN,
            is_active=True,
            is_staff=False,
        )
        self.student = User.objects.create_user(
            email="activity-student@example.ac.ke",
            password="test-password",
            role=User.Role.STUDENT,
            is_active=True,
        )

    def test_admin_can_create_published_activity(self):
        self.client.force_authenticate(user=self.admin)
        starts_at = timezone.now() + timedelta(days=2)

        response = self.client.post(
            "/api/activities/admin/create/",
            {
                "title": "Campus yoga",
                "type": Activity.Type.YOGA,
                "description": "A beginner-friendly session.",
                "starts_at": starts_at.isoformat(),
                "duration_minutes": 75,
                "location_text": "Campus hall",
                "capacity": 20,
                "fee_kes": 0,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        activity = Activity.objects.get(id=response.data["id"])
        self.assertEqual(activity.status, Activity.Status.PUBLISHED)
        self.assertEqual(activity.created_by, self.admin)
        self.assertEqual(activity.capacity, 20)

        self.client.force_authenticate(user=self.student)
        student_activities = self.client.get("/api/activities/")
        self.assertEqual(student_activities.status_code, 200)
        self.assertEqual(student_activities.data[0]["title"], "Campus yoga")

    def test_admin_can_upload_activity_photo_for_students(self):
        media_dir = TemporaryDirectory()
        self.addCleanup(media_dir.cleanup)
        override = override_settings(MEDIA_ROOT=media_dir.name)
        override.enable()
        self.addCleanup(override.disable)
        self.client.force_authenticate(user=self.admin)
        starts_at = timezone.now() + timedelta(days=2)

        response = self.client.post(
            "/api/activities/admin/create/",
            {
                "title": "Campus painting",
                "type": Activity.Type.PAINTING,
                "starts_at": starts_at.isoformat(),
                "duration_minutes": "75",
                "location_text": "Campus hall",
                "capacity": "20",
                "fee_kes": "0",
                "image": png_upload(),
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 201)
        self.assertIn("/media/activities/", response.data["image"])
        self.client.force_authenticate(user=self.student)
        student_response = self.client.get("/api/activities/")
        self.assertEqual(student_response.data[0]["image"], response.data["image"])

    def test_non_admin_cannot_create_activities(self):
        self.client.force_authenticate(user=self.student)

        response = self.client.post(
            "/api/activities/admin/create/",
            {
                "title": "Campus yoga",
                "type": Activity.Type.YOGA,
                "starts_at": (timezone.now() + timedelta(days=2)).isoformat(),
                "location_text": "Campus hall",
                "capacity": 20,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Activity.objects.exists())

    def test_admin_can_view_free_activity_registrations(self):
        activity = Activity.objects.create(
            title="Campus yoga",
            type=Activity.Type.YOGA,
            starts_at=timezone.now() + timedelta(days=2),
            location_text="Campus hall",
            capacity=20,
            fee_kes=0,
        )
        student = StudentProfile.objects.create(user=self.student, alias="Free attendee")
        ActivityRegistration.objects.create(activity=activity, student=student)
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(f"/api/activities/admin/{activity.id}/registrations/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(
            (response.data[0]["student_alias"], response.data[0]["status"], response.data[0]["fee_kes"], response.data[0]["payment_status"]),
            ("Free attendee", "registered", 0, "free"),
        )

    def test_students_cannot_view_activity_registrations(self):
        activity = Activity.objects.create(
            title="Campus yoga",
            type=Activity.Type.YOGA,
            starts_at=timezone.now() + timedelta(days=2),
            location_text="Campus hall",
            capacity=20,
        )
        self.client.force_authenticate(user=self.student)

        response = self.client.get(f"/api/activities/admin/{activity.id}/registrations/")

        self.assertEqual(response.status_code, 403)


class SeedActivitiesCommandTests(APITestCase):
    def test_seed_adds_free_and_paid_activities_once(self):
        from django.core.management import call_command
        from io import StringIO
        call_command("seed_activities", stdout=StringIO())
        call_command("seed_activities", stdout=StringIO())
        activities = Activity.objects.all()
        self.assertEqual(activities.count(), 18)
        self.assertTrue(activities.filter(fee_kes=0).exists())
        self.assertTrue(activities.filter(fee_kes__gt=0).exists())
        self.assertTrue(set(activities.values_list("type", flat=True)) >= {"painting", "hiking", "picnic", "trip"})
        self.assertFalse(activities.filter(starts_at__lt=timezone.now()).exists())

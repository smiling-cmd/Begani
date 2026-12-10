from rest_framework.test import APIClient, APITestCase

from accounts.models import StudentProfile, User


class AdminUserTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(email="a@x.com", password="p", role=User.Role.ADMIN, is_active=True)
        self.stu = User.objects.create_user(email="s@x.com", password="p", role=User.Role.STUDENT, is_active=True, phone="0711000000")
        StudentProfile.objects.create(user=self.stu, alias="Blue Fox")
        self.other = User.objects.create_user(email="o@x.com", password="p", role=User.Role.STUDENT, is_active=True)
        self.client.force_authenticate(self.admin)

    def test_list_and_search(self):
        self.assertEqual(len(self.client.get("/api/admin/users/").data), 2)
        rows = self.client.get("/api/admin/users/?q=blue").data
        self.assertEqual([r["email"] for r in rows], ["s@x.com"])

    def test_edit_email_and_phone(self):
        r = self.client.patch(f"/api/admin/users/{self.stu.pk}/", {"email": "New@X.com", "phone": "0722 111 222"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.stu.refresh_from_db()
        self.assertEqual((self.stu.email, self.stu.phone), ("new@x.com", "0722111222"))

    def test_duplicate_email_and_bad_phone_rejected(self):
        r = self.client.patch(f"/api/admin/users/{self.stu.pk}/", {"email": "O@x.com", "phone": "abc"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("email", r.data)
        self.assertIn("phone", r.data)

    def test_deactivate_and_cannot_touch_admins(self):
        r = self.client.post(f"/api/admin/users/{self.stu.pk}/active/", {"is_active": False}, format="json")
        self.assertFalse(r.data["is_active"])
        self.assertEqual(self.client.patch(f"/api/admin/users/{self.admin.pk}/", {"phone": "0700000000"}, format="json").status_code, 404)

    def test_non_admin_forbidden(self):
        c = APIClient()
        c.force_authenticate(self.stu)
        self.assertEqual(c.get("/api/admin/users/").status_code, 403)


class AdminCounsellorCreateTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(email="a@x.com", password="p", role=User.Role.ADMIN, is_active=True)
        self.client.force_authenticate(self.admin)

    def test_create_counsellor_sends_invite(self):
        from django.core import mail
        r = self.client.post("/api/admin/users/counsellors/", {
            "email": "Dr@X.com", "full_name": "Amina Otieno", "phone": "0712345678", "fee_kes": 1500, "type": "private",
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        user = User.objects.get(email="dr@x.com")
        self.assertTrue(user.is_active and not user.has_usable_password())
        self.assertEqual(user.therapist_profile.status, "approved")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/reset-password/", mail.outbox[0].body)

    def test_validation(self):
        r = self.client.post("/api/admin/users/counsellors/", {"email": "bad", "type": "private"}, format="json")
        self.assertEqual(r.status_code, 400)
        for k in ("email", "full_name", "fee_kes"):
            self.assertIn(k, r.data)


class RunJobsEndpointTests(APITestCase):
    def test_needs_the_secret(self):
        from django.test import override_settings
        with override_settings(CRON_SECRET=""):
            self.assertEqual(self.client.post("/api/admin/jobs/run/", HTTP_AUTHORIZATION="Bearer ").status_code, 404)
        with override_settings(CRON_SECRET="s3cret"):
            self.assertEqual(self.client.post("/api/admin/jobs/run/", HTTP_AUTHORIZATION="Bearer wrong").status_code, 404)
            ok = self.client.post("/api/admin/jobs/run/", HTTP_AUTHORIZATION="Bearer s3cret")
            self.assertEqual(ok.status_code, 200)
            self.assertIn("booking_requests", ok.data)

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

    def test_admin_can_change_student_alias(self):
        r = self.client.patch(
            f"/api/admin/users/{self.stu.pk}/",
            {"alias": "Red Panda"},
            format="json",
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn("alias", r.data)

        r = self.client.patch(
            f"/api/admin/users/{self.stu.pk}/",
            {"alias": "Red.Panda"},
            format="json",
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.stu.student_profile.refresh_from_db()
        self.assertEqual(self.stu.student_profile.alias, "Red.Panda")
        self.assertEqual(r.data["alias"], "Red.Panda")

    def test_editing_counsellor_does_not_require_alias(self):
        therapist_user = User.objects.create_user(
            email="therapist@example.com",
            password="p",
            role=User.Role.THERAPIST,
            is_active=True,
        )
        r = self.client.patch(
            f"/api/admin/users/{therapist_user.pk}/",
            {"full_name": "Amina Otieno", "phone": "0712345678", "email": "therapist@example.com"},
            format="json",
        )
        self.assertEqual(r.status_code, 200, r.data)

    def test_deactivate_and_cannot_touch_admins(self):
        r = self.client.post(f"/api/admin/users/{self.stu.pk}/active/", {"is_active": False}, format="json")
        self.assertFalse(r.data["is_active"])
        self.assertEqual(self.client.patch(f"/api/admin/users/{self.admin.pk}/", {"phone": "0700000000"}, format="json").status_code, 404)

    def test_non_admin_forbidden(self):
        c = APIClient()
        c.force_authenticate(self.stu)
        self.assertEqual(c.get("/api/admin/users/").status_code, 403)

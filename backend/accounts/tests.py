import json
import re
from io import BytesIO
from tempfile import TemporaryDirectory
from datetime import timedelta
from typing import cast
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.test import override_settings
from PIL import Image
from rest_framework.test import APIClient, APITestCase

from django.utils import timezone

from counsellors.models import TherapistProfile
from .models import StudentProfile, User, VerificationCode


def png_upload(filename="profile.png"):
    image = BytesIO()
    Image.new("RGB", (1, 1), color="green").save(image, format="PNG")
    return SimpleUploadedFile(filename, image.getvalue(), content_type="image/png")


class RegistrationSignInTests(APITestCase):
    def setUp(self):
        self.client = APIClient()

    def test_public_registration_creates_student_accounts_only(self):
        password = "test-password"
        registration = cast(
            HttpResponse,
            self.client.post(
                "/api/auth/register/",
                {
                    "email": "new-student@jkuat.ac.ke",
                    "password": password,
                    "phone": "0712345678",
                    "role": User.Role.THERAPIST,
                },
                format="json",
            ),
        )
        self.assertEqual(registration.status_code, 201)
        # The account stays off until the emailed code is entered.
        self.assertFalse(User.objects.get(email="new-student@jkuat.ac.ke").is_active)
        code = re.search(r"code is (\d{6})", mail.outbox[-1].body).group(1)
        self.client.post("/api/auth/verify-email/", {"email": "new-student@jkuat.ac.ke", "code": code}, format="json")

        token_response = cast(
            HttpResponse,
            self.client.post(
                "/api/token/",
                {"email": "new-student@jkuat.ac.ke", "password": password},
                format="json",
            ),
        )
        self.assertEqual(token_response.status_code, 200)
        access_token = json.loads(token_response.content)["access"]

        profile_response = cast(
            HttpResponse,
            self.client.get(
                "/api/auth/me/",
                HTTP_AUTHORIZATION=f"Bearer {access_token}",
            ),
        )
        self.assertEqual(profile_response.status_code, 200)
        profile = json.loads(profile_response.content)
        # A role supplied by the public sign-up form must be ignored.
        self.assertEqual(profile["role"], User.Role.STUDENT)
        self.assertEqual(profile["full_name"], "")

        rejected = cast(
            HttpResponse,
            self.client.post(
                "/api/auth/register/",
                {"email": "new-therapist@example.com", "password": password},
                format="json",
            ),
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertFalse(User.objects.filter(email="new-therapist@example.com").exists())

    def test_public_registration_rejects_non_university_student_email(self):
        response = self.client.post(
            "/api/auth/register/",
            {"email": "student@gmail.com", "password": "test-password"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)
        self.assertFalse(User.objects.filter(email="student@gmail.com").exists())


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class UserProfileUpdateTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="therapist@example.com",
            password="test-password",
            role="therapist",
            phone="0711111111",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_updates_phone_without_changing_read_only_fields(self):
        response = self.client.patch(
            "/api/auth/me/update/",
            {"phone": "0722222222", "email": "changed@example.com", "role": "admin"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, "0722222222")
        self.assertEqual(self.user.email, "therapist@example.com")
        self.assertEqual(self.user.role, "therapist")

    def test_updates_full_name_and_returns_trimmed_value(self):
        response = cast(
            HttpResponse,
            self.client.patch(
                "/api/auth/me/update/",
                {"full_name": "  Amina Njoroge  "},
                format="json",
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.full_name, "Amina Njoroge")
        self.assertEqual(json.loads(response.content)["full_name"], "Amina Njoroge")

    def test_non_students_cannot_set_a_public_alias(self):
        response = self.client.patch(
            "/api/auth/me/update/",
            {"alias": "counsellor"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("alias", response.data)

    def test_rejects_blank_full_name(self):
        response = cast(
            HttpResponse,
            self.client.patch(
                "/api/auth/me/update/",
                {"full_name": "   "},
                format="json",
            ),
        )

        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.full_name, "")

    def test_profile_includes_absolute_student_photo_url_when_available(self):
        student = User.objects.create_user(
            email="photo-student@example.com",
            password="test-password",
            role=User.Role.STUDENT,
        )
        StudentProfile.objects.create(
            user=student,
            alias="PhotoStudent",
            photo="student_photos/profile.jpg",
        )
        self.client.force_authenticate(user=student)

        response = self.client.get("/api/auth/me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["photo"],
            "http://testserver/media/student_photos/profile.jpg",
        )

    def test_profile_photo_upload_works_for_student_therapist_and_admin(self):
        media_dir = TemporaryDirectory()
        self.addCleanup(media_dir.cleanup)
        override = override_settings(MEDIA_ROOT=media_dir.name)
        override.enable()
        self.addCleanup(override.disable)

        student = User.objects.create_user(
            email="photo-upload-student@example.com",
            password="test-password",
            role=User.Role.STUDENT,
        )
        student_profile = StudentProfile.objects.create(user=student, alias="PhotoUploadStudent")
        therapist = User.objects.create_user(
            email="photo-upload-therapist@example.com",
            password="test-password",
            role=User.Role.THERAPIST,
        )
        therapist_profile = TherapistProfile.objects.create(
            user=therapist,
            type=TherapistProfile.Type.PRIVATE,
            category=TherapistProfile.Category.COUNSELLOR,
            display_name="Photo Upload Therapist",
            format=TherapistProfile.Format.ONLINE,
        )
        admin = User.objects.create_user(
            email="photo-upload-admin@example.com",
            password="test-password",
            role=User.Role.ADMIN,
        )

        for user, profile, field_name in (
            (student, student_profile, "photo"),
            (therapist, therapist_profile, "profile_image"),
            (admin, admin, "profile_photo"),
        ):
            with self.subTest(role=user.role):
                self.client.force_authenticate(user=user)
                response = self.client.patch(
                    "/api/auth/me/update/",
                    {"photo_upload": png_upload()},
                    format="multipart",
                )
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.data["photo"].startswith("http://testserver/media/"))
                profile.refresh_from_db()
                self.assertTrue(getattr(profile, field_name).name)

    def test_student_can_set_a_distinct_public_alias(self):
        student = User.objects.create_user(
            email="student@example.com",
            password="test-password",
            role=User.Role.STUDENT,
        )
        profile = StudentProfile.objects.create(user=student, alias="Student_123abc")
        self.client.force_authenticate(user=student)

        response = cast(
            HttpResponse,
            self.client.patch(
                "/api/auth/me/update/",
                {"full_name": "Amina Njoroge", "alias": "  Amina.N  "},
                format="json",
            ),
        )

        self.assertEqual(response.status_code, 200)
        profile.refresh_from_db()
        self.assertEqual(profile.alias, "Amina.N")
        self.assertEqual(json.loads(response.content)["alias"], "Amina.N")

    def test_rejects_aliases_used_by_another_student_case_insensitively(self):
        student = User.objects.create_user(
            email="student@example.com",
            password="test-password",
            role=User.Role.STUDENT,
        )
        profile = StudentProfile.objects.create(user=student, alias="Student_123abc")
        other_student = User.objects.create_user(
            email="other-student@example.com",
            password="test-password",
            role=User.Role.STUDENT,
        )
        StudentProfile.objects.create(user=other_student, alias="Yvonne")
        self.client.force_authenticate(user=student)

        response = cast(
            HttpResponse,
            self.client.patch(
                "/api/auth/me/update/",
                {"alias": "yvonne"},
                format="json",
            ),
        )

        self.assertEqual(response.status_code, 400)
        profile.refresh_from_db()
        self.assertEqual(profile.alias, "Student_123abc")


from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import override_settings

from .google_auth import GoogleAuthError


@override_settings(FRONTEND_URL="https://app.begani.test", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PasswordResetTests(APITestCase):
    def setUp(self):
        cache.clear()  # rate limits are kept in the cache
        self.user = User.objects.create_user(
            email="reset@jkuat.ac.ke", password="old-password-123", role=User.Role.STUDENT,
            full_name="Reset Student", is_active=True,
        )

    def request_link(self, email="reset@jkuat.ac.ke"):
        response = self.client.post("/api/auth/password-reset/", {"email": email}, format="json")
        self.assertEqual(response.status_code, 200)
        return response

    def link_parts(self):
        import re
        match = re.search(r"/reset-password/([^/\s]+)/([^/\s]+)", mail.outbox[-1].body)
        self.assertIsNotNone(match)
        return match.group(1), match.group(2)

    def test_known_and_unknown_emails_get_the_same_reply(self):
        known = self.request_link()
        unknown = self.request_link("nobody@jkuat.ac.ke")
        self.assertEqual(known.data, unknown.data)
        self.assertEqual(len(mail.outbox), 1)  # only the real account was emailed

    def test_email_contains_a_link_to_the_frontend(self):
        self.request_link()
        self.assertEqual(mail.outbox[0].to, ["reset@jkuat.ac.ke"])
        self.assertIn("https://app.begani.test/reset-password/", mail.outbox[0].body)

    def test_requires_an_email(self):
        self.assertEqual(self.client.post("/api/auth/password-reset/", {}, format="json").status_code, 400)

    def test_inactive_accounts_are_not_emailed(self):
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.request_link()
        self.assertEqual(len(mail.outbox), 0)

    def test_link_sets_a_new_password_and_works_only_once(self):
        self.request_link()
        uid, token = self.link_parts()
        done = self.client.post("/api/auth/password-reset/confirm/", {"uid": uid, "token": token, "password": "brand-new-pass-456"}, format="json")
        self.assertEqual(done.status_code, 200)
        self.assertEqual(self.client.post("/api/token/", {"email": "reset@jkuat.ac.ke", "password": "brand-new-pass-456"}, format="json").status_code, 200)
        self.assertEqual(self.client.post("/api/token/", {"email": "reset@jkuat.ac.ke", "password": "old-password-123"}, format="json").status_code, 401)
        again = self.client.post("/api/auth/password-reset/confirm/", {"uid": uid, "token": token, "password": "another-pass-789"}, format="json")
        self.assertEqual(again.status_code, 400)

    def test_rejects_weak_passwords_and_keeps_the_link_usable(self):
        self.request_link()
        uid, token = self.link_parts()
        weak = self.client.post("/api/auth/password-reset/confirm/", {"uid": uid, "token": token, "password": "123"}, format="json")
        self.assertEqual(weak.status_code, 400)
        self.assertIn("password", weak.data)
        ok = self.client.post("/api/auth/password-reset/confirm/", {"uid": uid, "token": token, "password": "a-strong-pass-321"}, format="json")
        self.assertEqual(ok.status_code, 200)

    def test_rejects_tampered_links(self):
        self.request_link()
        uid, token = self.link_parts()
        for payload in (
            {"uid": uid, "token": token[:-2] + "xx", "password": "a-strong-pass-321"},
            {"uid": "bad", "token": token, "password": "a-strong-pass-321"},
            {"uid": "", "token": "", "password": "a-strong-pass-321"},
        ):
            self.assertEqual(self.client.post("/api/auth/password-reset/confirm/", payload, format="json").status_code, 400)

    @override_settings(PASSWORD_RESET_TIMEOUT=-1)
    def test_expired_links_are_rejected(self):
        self.request_link()
        uid, token = self.link_parts()
        self.assertEqual(self.client.post("/api/auth/password-reset/confirm/", {"uid": uid, "token": token, "password": "a-strong-pass-321"}, format="json").status_code, 400)


@override_settings(GOOGLE_CLIENT_ID="test-client-id.apps.googleusercontent.com")
class GoogleLoginTests(APITestCase):
    URL = "/api/auth/google/"

    def setUp(self):
        cache.clear()

    def sign_in(self, info=None, error=None):
        target = "accounts.views.verify_google_credential"
        with patch(target, side_effect=error) if error else patch(target, return_value=info):
            return self.client.post(self.URL, {"credential": "fake-token"}, format="json")

    def test_new_verified_gmail_is_rejected_for_student_signup(self):
        response = self.sign_in({"email": "New.Person@gmail.com", "email_verified": True, "name": "New Person"})

        self.assertEqual(response.status_code, 400)
        self.assertIn(".ac.ke", response.data["detail"])
        self.assertFalse(User.objects.filter(email="new.person@gmail.com").exists())

    def test_new_verified_university_email_creates_a_student_and_returns_tokens(self):
        response = self.sign_in({"email": "New.Person@students.jkuat.ac.ke", "email_verified": True, "name": "New Person"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["created"])
        user = User.objects.get(email="new.person@students.jkuat.ac.ke")
        self.assertEqual(user.role, User.Role.STUDENT)
        self.assertEqual(user.full_name, "New Person")
        self.assertFalse(user.has_usable_password())
        self.assertTrue(StudentProfile.objects.filter(user=user).exists())
        me = self.client.get("/api/auth/me/", HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        self.assertEqual(me.status_code, 200)

    def test_existing_account_signs_in_without_creating_another(self):
        User.objects.create_user(email="old@jkuat.ac.ke", password="x-password-1", role=User.Role.STUDENT, is_active=True)
        response = self.sign_in({"email": "old@jkuat.ac.ke", "email_verified": True, "name": "Old"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["created"])
        self.assertEqual(User.objects.filter(email="old@jkuat.ac.ke").count(), 1)

    def test_existing_therapist_keeps_their_role(self):
        User.objects.create_user(email="doc@example.com", password="x-password-1", role=User.Role.THERAPIST, is_active=True)
        response = self.sign_in({"email": "doc@example.com", "email_verified": True})
        self.assertEqual(response.status_code, 200)
        me = self.client.get("/api/auth/me/", HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        self.assertEqual(me.data["role"], User.Role.THERAPIST)

    def test_unverified_google_email_is_rejected(self):
        self.assertEqual(self.sign_in({"email": "someone@gmail.com", "email_verified": False}).status_code, 400)

    def test_inactive_account_is_refused(self):
        User.objects.create_user(email="off@jkuat.ac.ke", password="x-password-1", role=User.Role.STUDENT, is_active=False)
        self.assertEqual(self.sign_in({"email": "off@jkuat.ac.ke", "email_verified": True}).status_code, 403)

    def test_invalid_google_token_is_rejected(self):
        self.assertEqual(self.sign_in(error=GoogleAuthError("bad")).status_code, 401)

    def test_missing_credential_is_rejected(self):
        self.assertEqual(self.client.post(self.URL, {}, format="json").status_code, 400)

    @override_settings(GOOGLE_CLIENT_ID="")
    def test_reports_when_google_is_not_configured(self):
        self.assertEqual(self.client.post(self.URL, {"credential": "x"}, format="json").status_code, 503)

    def test_verifier_turns_bad_tokens_into_401(self):
        # The real verifier wrapper runs; only Google's library call is replaced.
        with patch("accounts.google_auth.id_token.verify_oauth2_token", side_effect=ValueError("Wrong number of segments")):
            response = self.client.post(self.URL, {"credential": "not.a.jwt"}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_verifier_rejects_tokens_from_another_issuer(self):
        with patch("accounts.google_auth.id_token.verify_oauth2_token", return_value={"iss": "evil.example.com", "email": "a@jkuat.ac.ke", "email_verified": True}):
            response = self.client.post(self.URL, {"credential": "x.y.z"}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_google_being_unreachable_is_a_503_not_a_crash(self):
        from google.auth.exceptions import TransportError
        with patch("accounts.google_auth.id_token.verify_oauth2_token", side_effect=TransportError("offline")):
            response = self.client.post(self.URL, {"credential": "x.y.z"}, format="json")
        self.assertEqual(response.status_code, 503)


class EmailVerificationTests(APITestCase):
    EMAIL = "verify-me@jkuat.ac.ke"
    PASSWORD = "test-password-123"

    def setUp(self):
        cache.clear()  # the sign-up and code limits are counted per client

    def register(self, **extra):
        return self.client.post(
            "/api/auth/register/", {"email": self.EMAIL, "password": self.PASSWORD, "full_name": "Verify Me", **extra}, format="json"
        )

    def sent_code(self):
        return re.search(r"code is (\d{6})", mail.outbox[-1].body).group(1)

    def verify(self, code, email=None):
        return self.client.post("/api/auth/verify-email/", {"email": email or self.EMAIL, "code": code}, format="json")

    def test_register_emails_a_code_and_keeps_account_off(self):
        response = self.register()
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["verification_required"])
        self.assertEqual(mail.outbox[-1].to, [self.EMAIL])
        user = User.objects.get(email=self.EMAIL)
        self.assertFalse(user.is_active)
        self.assertIsNone(user.email_verified_at)
        self.assertEqual(user.full_name, "Verify Me")
        self.assertTrue(StudentProfile.objects.filter(user=user).exists())

    def test_gmail_signup_is_rejected_for_students(self):
        email = "verify-me+student@gmail.com"
        response = self.register(email=email)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(email=email).exists())

    def test_cannot_sign_in_before_verifying_and_is_told_why(self):
        self.register()
        res = self.client.post("/api/token/", {"email": self.EMAIL, "password": self.PASSWORD}, format="json")
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()["code"], "email_not_verified")
        wrong = self.client.post("/api/token/", {"email": self.EMAIL, "password": "nope-nope-1"}, format="json")
        self.assertEqual(wrong.status_code, 401)

    def test_right_code_activates_and_returns_tokens(self):
        self.register()
        res = self.verify(self.sent_code())
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.json())
        user = User.objects.get(email=self.EMAIL)
        self.assertTrue(user.is_active)
        self.assertIsNotNone(user.email_verified_at)
        signed_in = self.client.post("/api/token/", {"email": self.EMAIL, "password": self.PASSWORD}, format="json")
        self.assertEqual(signed_in.status_code, 200)

    def test_code_works_only_once(self):
        self.register()
        code = self.sent_code()
        self.assertEqual(self.verify(code).status_code, 200)
        self.assertEqual(self.verify(code).status_code, 400)

    def test_wrong_code_is_refused_and_five_wrong_guesses_burn_the_code(self):
        self.register()
        code = self.sent_code()
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.assertEqual(self.verify(wrong).status_code, 400)
        self.assertEqual(self.verify(code).status_code, 400)
        self.assertFalse(User.objects.get(email=self.EMAIL).is_active)

    def test_expired_code_is_refused(self):
        self.register()
        VerificationCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.verify(self.sent_code()).status_code, 400)

    def test_resend_gives_a_new_code_and_the_old_one_stops_working(self):
        self.register()
        old = self.sent_code()
        VerificationCode.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        self.assertEqual(self.client.post("/api/auth/resend-code/", {"email": self.EMAIL}, format="json").status_code, 200)
        self.assertEqual(len(mail.outbox), 2)
        new = self.sent_code()
        if new != old:
            self.assertEqual(self.verify(old).status_code, 400)
        self.assertEqual(self.verify(new).status_code, 200)

    def test_resend_inside_a_minute_sends_nothing_and_unknown_emails_look_the_same(self):
        self.register()
        first = self.client.post("/api/auth/resend-code/", {"email": self.EMAIL}, format="json")
        unknown = self.client.post("/api/auth/resend-code/", {"email": "ghost@jkuat.ac.ke"}, format="json")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(first.json(), unknown.json())

    def test_unverified_address_can_sign_up_again_with_a_new_password(self):
        self.register()
        again = self.client.post(
            "/api/auth/register/", {"email": self.EMAIL, "password": "another-pass-456", "full_name": "Real Owner"}, format="json"
        )
        self.assertEqual(again.status_code, 201)
        self.assertEqual(User.objects.filter(email=self.EMAIL).count(), 1)
        self.assertEqual(StudentProfile.objects.filter(user__email=self.EMAIL).count(), 1)
        self.assertEqual(self.verify(self.sent_code()).status_code, 200)
        self.assertEqual(
            self.client.post("/api/token/", {"email": self.EMAIL, "password": "another-pass-456"}, format="json").status_code, 200
        )
        self.assertEqual(
            self.client.post("/api/token/", {"email": self.EMAIL, "password": self.PASSWORD}, format="json").status_code, 401
        )

    def test_verified_or_switched_off_accounts_cannot_be_taken_over(self):
        self.register()
        self.verify(self.sent_code())
        self.assertEqual(self.register(password="hijack-pass-999").status_code, 400)
        banned = User.objects.create_user(email="banned@jkuat.ac.ke", password="x", role=User.Role.STUDENT, is_active=False, email_verified_at=timezone.now())
        res = self.client.post("/api/auth/register/", {"email": banned.email, "password": "hijack-pass-999"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.verify("123456", email=banned.email).status_code, 400)

    def test_deactivated_old_account_is_never_reactivated_by_a_code(self):
        user = User.objects.create_user(email="old@jkuat.ac.ke", password="x", role=User.Role.STUDENT, is_active=False, email_verified_at=timezone.now())
        self.assertEqual(self.client.post("/api/auth/resend-code/", {"email": user.email}, format="json").status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_email_failure_does_not_break_sign_up_and_resend_recovers(self):
        with mock.patch("accounts.otp.send_mail", side_effect=OSError("smtp down")):
            res = self.register()
        self.assertEqual(res.status_code, 201)
        self.assertFalse(res.json()["email_sent"])
        VerificationCode.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        self.client.post("/api/auth/resend-code/", {"email": self.EMAIL}, format="json")
        self.assertEqual(self.verify(self.sent_code()).status_code, 200)

    def test_garbage_codes_are_refused(self):
        self.register()
        for bad in ("", "abc123", "12345", "1234567", None):
            self.assertEqual(self.verify(bad).status_code, 400)

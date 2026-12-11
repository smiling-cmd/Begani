from datetime import date, datetime, time, timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image

from rest_framework.test import APITestCase

from accounts.models import User
from .models import AvailabilitySlot, TherapistProfile, TherapistVerification


def png_upload(filename='therapist.png'):
    image = BytesIO()
    Image.new('RGB', (1, 1), color='blue').save(image, format='PNG')
    return SimpleUploadedFile(filename, image.getvalue(), content_type='image/png')


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class AdminTherapistAPITests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email='university-admin@example.com',
            password='test-password',
            role=User.Role.ADMIN,
            is_active=True,
            is_staff=False,
        )
        self.therapist_user = User.objects.create_user(
            email='therapist@example.com',
            password='test-password',
            role=User.Role.THERAPIST,
            is_active=True,
        )
        self.therapist = TherapistProfile.objects.create(
            user=self.therapist_user,
            type=TherapistProfile.Type.PRIVATE,
            category=TherapistProfile.Category.COUNSELLOR,
            display_name='Pending therapist',
            format=TherapistProfile.Format.ONLINE,
            status=TherapistProfile.Status.PENDING,
        )

    def test_role_admin_can_list_all_therapists_without_is_staff(self):
        TherapistVerification.objects.create(
            therapist=self.therapist,
            registration_body='Professional Board',
            registration_number='REG-123',
            licence_expiry=date(2030, 1, 1),
        )
        self.client.force_authenticate(user=self.admin)

        response = self.client.get('/api/counsellors/admin/list/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['email'], self.therapist_user.email)
        self.assertEqual(response.data[0]['registration_number'], 'REG-123')
        self.assertEqual(response.data[0]['licence_expiry'], date(2030, 1, 1))

    def test_non_admin_cannot_list_or_approve_therapists(self):
        self.client.force_authenticate(user=self.therapist_user)

        list_response = self.client.get('/api/counsellors/admin/list/')
        action_response = self.client.post(
            f'/api/counsellors/admin/{self.therapist.id}/approve/',
            {'action': 'approve'},
            format='json',
        )

        self.assertEqual(list_response.status_code, 403)
        self.assertEqual(action_response.status_code, 403)
        self.therapist.refresh_from_db()
        self.assertEqual(self.therapist.status, TherapistProfile.Status.PENDING)

    def test_approval_requires_registration_details(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            f'/api/counsellors/admin/{self.therapist.id}/approve/',
            {'action': 'approve'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.therapist.refresh_from_db()
        self.assertEqual(self.therapist.status, TherapistProfile.Status.PENDING)

    def test_admin_can_approve_and_reject_therapists(self):
        self.therapist.profile_image = 'therapist_profiles/test.png'
        self.therapist.save(update_fields=['profile_image'])
        TherapistVerification.objects.create(
            therapist=self.therapist,
            registration_body='Professional Board',
            registration_number='REG-123',
            licence_expiry=date(2030, 1, 1),
            register_checked=True,
            licence_current=True,
            category_matches=True,
            id_matched=True,
            certificates_seen=True,
        )
        self.client.force_authenticate(user=self.admin)

        approve_response = self.client.post(
            f'/api/counsellors/admin/{self.therapist.id}/approve/',
            {'action': 'approve'},
            format='json',
        )

        self.assertEqual(approve_response.status_code, 200)
        self.therapist.refresh_from_db()
        self.assertEqual(self.therapist.status, TherapistProfile.Status.APPROVED)

        reject_response = self.client.post(
            f'/api/counsellors/admin/{self.therapist.id}/approve/',
            {'action': 'reject'},
            format='json',
        )
        self.assertEqual(reject_response.status_code, 200)
        self.therapist.refresh_from_db()
        self.assertEqual(self.therapist.status, TherapistProfile.Status.SUSPENDED)

    def test_approval_requires_a_profile_photo(self):
        TherapistVerification.objects.create(
            therapist=self.therapist,
            registration_body='Professional Board',
            registration_number='REG-123',
            licence_expiry=date(2030, 1, 1),
            register_checked=True,
            licence_current=True,
            category_matches=True,
            id_matched=True,
            certificates_seen=True,
        )
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            f'/api/counsellors/admin/{self.therapist.id}/approve/',
            {'action': 'approve'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('profile photo', response.data['error'])

    def test_admin_must_upload_a_therapist_photo_when_creating_account(self):
        self.client.force_authenticate(user=self.admin)
        media_dir = TemporaryDirectory()
        self.addCleanup(media_dir.cleanup)
        override = override_settings(MEDIA_ROOT=media_dir.name)
        override.enable()
        self.addCleanup(override.disable)
        payload = {
            'email': 'new-therapist@example.com',
            'full_name': 'New Therapist',
            'display_name': 'New Therapist',
            'type': 'private',
            'category': 'counsellor',
            'format': 'online',
            'fee_kes': '500',
            'registration_body': 'Professional Board',
            'registration_number': 'REG-NEW',
            'licence_expiry': '2030-01-01',
            'profile_image': png_upload(),
        }

        missing_photo = self.client.post(
            '/api/counsellors/admin/create/',
            {key: value for key, value in payload.items() if key != 'profile_image'},
            format='multipart',
        )
        self.assertEqual(missing_photo.status_code, 400)
        self.assertIn('profile_image', missing_photo.data)

        response = self.client.post('/api/counsellors/admin/create/', payload, format='multipart')

        self.assertEqual(response.status_code, 201)
        created = TherapistProfile.objects.get(user__email='new-therapist@example.com')
        self.assertTrue(created.profile_image.name)


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class TherapistAvailabilityAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='availability@example.com',
            password='test-password',
            role=User.Role.THERAPIST,
            is_active=True,
        )
        self.therapist = TherapistProfile.objects.create(
            user=self.user,
            type=TherapistProfile.Type.PRIVATE,
            category=TherapistProfile.Category.COUNSELLOR,
            display_name='Available therapist',
            format=TherapistProfile.Format.ONLINE,
            session_length_minutes=50,
            profile_image='therapist_profiles/test.png',
            status=TherapistProfile.Status.APPROVED,
        )
        self.client.force_authenticate(user=self.user)

    def test_public_therapist_list_requires_a_profile_photo(self):
        student = User.objects.create_user(
            email='photo-required-student@example.com',
            password='test-password',
            role=User.Role.STUDENT,
            is_active=True,
        )
        self.therapist.profile_image = ''
        self.therapist.save(update_fields=['profile_image'])
        self.client.force_authenticate(user=student)

        hidden = self.client.get('/api/counsellors/')

        self.assertEqual(hidden.status_code, 200)
        self.assertEqual(hidden.data, [])

        self.therapist.profile_image = 'therapist_profiles/test.png'
        self.therapist.save(update_fields=['profile_image'])

        visible = self.client.get('/api/counsellors/')

        self.assertEqual(visible.status_code, 200)
        self.assertEqual(len(visible.data), 1)

    def test_can_create_slot_using_configured_session_length(self):
        starts_at = timezone.now() + timedelta(days=1)
        response = self.client.post(
            '/api/counsellors/availability/create/',
            {'starts_at': starts_at.isoformat()},
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        slot = AvailabilitySlot.objects.get(id=response.data['id'])
        self.assertEqual(slot.ends_at - slot.starts_at, timedelta(minutes=50))

    def test_weekly_availability_creates_session_length_slots(self):
        starts_on = timezone.localdate() + timedelta(days=1)
        day = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')[starts_on.weekday()]

        response = self.client.post(
            '/api/counsellors/availability/weekly/',
            {
                'days_of_week': [day],
                'starts_on': starts_on.isoformat(),
                'start_time': '09:00',
                'end_time': '12:00',
                'weeks': 2,
                'time_zone': 'UTC',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(len(response.data), 6)
        self.assertEqual(
            AvailabilitySlot.objects.filter(pattern__isnull=False).count(),
            6,
        )
        self.assertTrue(all(
            slot.ends_at - slot.starts_at == timedelta(minutes=50)
            for slot in AvailabilitySlot.objects.filter(pattern__isnull=False)
        ))

    def test_weekly_availability_rejects_conflicts_without_partial_slots(self):
        starts_on = timezone.localdate() + timedelta(days=1)
        day = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')[starts_on.weekday()]
        conflict_start = timezone.make_aware(datetime.combine(starts_on + timedelta(days=7), time(10)))
        AvailabilitySlot.objects.create(
            therapist=self.therapist,
            starts_at=conflict_start,
            ends_at=conflict_start + timedelta(minutes=50),
        )

        response = self.client.post(
            '/api/counsellors/availability/weekly/',
            {
                'days_of_week': [day],
                'starts_on': starts_on.isoformat(),
                'start_time': '09:00',
                'end_time': '12:00',
                'weeks': 2,
                'time_zone': 'UTC',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(AvailabilitySlot.objects.count(), 1)
        self.assertFalse(self.therapist.availability_patterns.exists())

    def test_students_cannot_create_weekly_availability(self):
        student = User.objects.create_user(
            email='availability-student@example.com',
            password='test-password',
            role=User.Role.STUDENT,
        )
        self.client.force_authenticate(user=student)

        response = self.client.post(
            '/api/counsellors/availability/weekly/',
            {
                'days_of_week': ['mon'],
                'starts_on': (timezone.localdate() + timedelta(days=1)).isoformat(),
                'start_time': '09:00',
                'end_time': '12:00',
                'weeks': 2,
                'time_zone': 'UTC',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(AvailabilitySlot.objects.count(), 0)

    def test_public_profile_only_lists_future_open_slots(self):
        now = timezone.now()
        past = AvailabilitySlot.objects.create(
            therapist=self.therapist,
            starts_at=now - timedelta(days=1),
            ends_at=now - timedelta(days=1) + timedelta(minutes=50),
        )
        future = AvailabilitySlot.objects.create(
            therapist=self.therapist,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1) + timedelta(minutes=50),
        )

        response = self.client.get(f'/api/counsellors/{self.therapist.id}/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual([slot['id'] for slot in response.data['slots']], [str(future.id)])
        self.assertNotIn(str(past.id), [slot['id'] for slot in response.data['slots']])

    def test_can_remove_open_slot_but_not_booked_slot(self):
        starts_at = timezone.now() + timedelta(days=2)
        slot = AvailabilitySlot.objects.create(
            therapist=self.therapist,
            starts_at=starts_at,
            ends_at=starts_at + timedelta(minutes=50),
            status=AvailabilitySlot.Status.OPEN,
        )

        remove_response = self.client.delete(
            f'/api/counsellors/availability/{slot.id}/'
        )
        self.assertEqual(remove_response.status_code, 204)
        slot.refresh_from_db()
        self.assertEqual(slot.status, AvailabilitySlot.Status.REMOVED)

        slot.status = AvailabilitySlot.Status.BOOKED
        slot.save(update_fields=['status'])
        remove_booked_response = self.client.delete(
            f'/api/counsellors/availability/{slot.id}/'
        )
        self.assertEqual(remove_booked_response.status_code, 409)

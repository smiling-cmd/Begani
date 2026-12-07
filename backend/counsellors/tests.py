from datetime import date, timedelta
from django.utils import timezone

from rest_framework.test import APITestCase

from accounts.models import User
from .models import AvailabilitySlot, TherapistProfile, TherapistVerification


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
            status=TherapistProfile.Status.APPROVED,
        )
        self.client.force_authenticate(user=self.user)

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

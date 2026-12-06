from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import ClassGroup, StudentProfile, University, User
from activities.models import Activity, ActivityRegistration
from bookings.models import Booking, NoShowReport
from counsellors.models import AvailabilitySlot, TherapistProfile
from payments.models import Payment, Payout


DEMO_STUDENTS = [
    ("avery@begani.test", "quietfox", "Avery"),
    ("brian@begani.test", "brightowl", "Brian"),
    ("celia@begani.test", "gentlebird", "Celia"),
    ("diana@begani.test", "calmriver", "Diana"),
    ("elvis@begani.test", "steadykite", "Elvis"),
    ("fatima@begani.test", "warmmoon", "Fatima"),
]


class Command(BaseCommand):
    help = "Seed repeatable demo users, bookings, payments, activities and reports."

    def add_arguments(self, parser):
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Remove only records created by this demo seed and their demo users.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options["clear"]:
            self._clear()
            return

        call_command("seed_therapists", stdout=self.stdout)
        call_command("seed_activities", stdout=self.stdout)

        university, _ = University.objects.get_or_create(
            email_domain="jkuat.ac.ke",
            defaults={"name": "Jomo Kenyatta University of Agriculture and Technology"},
        )
        groups = {}
        for name in ("Year 1 - Computing", "Year 2 - Engineering", "Year 3 - Business"):
            groups[name], _ = ClassGroup.objects.get_or_create(university=university, name=name)

        students = []
        now = timezone.now()
        for index, (email, alias, preferred_name) in enumerate(DEMO_STUDENTS):
            month_start = now.replace(day=1, hour=8, minute=0, second=0, microsecond=0)
            demo_joined_at = month_start + timedelta(days=min(index * 2, max(0, now.day - 1)))
            user, created = User.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": preferred_name,
                    "role": User.Role.STUDENT,
                    "is_active": True,
                    "email_verified_at": now,
                },
            )
            if created:
                user.set_password("changeme123")
                user.save(update_fields=["password"])
            user.date_joined = demo_joined_at
            user.is_active = True
            user.save(update_fields=["date_joined", "is_active"])

            profile, _ = StudentProfile.objects.get_or_create(
                user=user,
                defaults={
                    "alias": alias,
                    "preferred_name": preferred_name,
                    "class_group": list(groups.values())[index % len(groups)],
                    "course": ("Computer Science" if index % 2 == 0 else "Engineering"),
                },
            )
            students.append(profile)

        therapist = TherapistProfile.objects.filter(status=TherapistProfile.Status.APPROVED).order_by("display_name").first()
        if not therapist:
            therapist = TherapistProfile.objects.order_by("display_name").first()

        created_bookings = 0
        for index, student in enumerate(students[:5]):
            starts_at = now - timedelta(days=14 - index * 3) if index < 3 else now + timedelta(days=index - 1)
            slot, _ = AvailabilitySlot.objects.get_or_create(
                therapist=therapist,
                starts_at=starts_at,
                ends_at=starts_at + timedelta(minutes=50),
                defaults={"status": AvailabilitySlot.Status.BOOKED},
            )
            status = (
                Booking.Status.COMPLETED if index == 0
                else Booking.Status.THERAPIST_NO_SHOW if index == 1
                else Booking.Status.CONFIRMED if index == 2
                else Booking.Status.REQUESTED if index == 3
                else Booking.Status.CANCELLED_BY_STUDENT
            )
            booking, was_created = Booking.objects.get_or_create(
                student=student,
                therapist=therapist,
                slot=slot,
                defaults={
                    "starts_at": starts_at,
                    "status": status,
                    "fee_kes_snapshot": therapist.fee_kes or 2500,
                    "confirm_by": starts_at - timedelta(hours=2),
                },
            )
            if was_created:
                created_bookings += 1
                if status in (Booking.Status.COMPLETED, Booking.Status.THERAPIST_NO_SHOW):
                    Payment.objects.get_or_create(
                        booking=booking,
                        reference=f"demo_payment_{booking.id.hex}",
                        defaults={
                            "amount": booking.fee_kes_snapshot,
                            "status": Payment.Status.SUCCEEDED,
                            "paid_at": now - timedelta(days=15),
                        },
                    )
                if status == Booking.Status.COMPLETED:
                    Payout.objects.get_or_create(
                        booking=booking,
                        defaults={
                            "gross_kes": booking.fee_kes_snapshot,
                            "commission_rate_percent": 10,
                            "net_kes": int(booking.fee_kes_snapshot * 0.9),
                            "status": Payout.Status.PAID,
                            "paid_at": now - timedelta(days=13),
                        },
                    )

        first_completed = Booking.objects.filter(
            student__in=students[:3],
            therapist=therapist,
            status=Booking.Status.COMPLETED,
        ).first()
        first_missed = Booking.objects.filter(
            student__in=students[:3],
            therapist=therapist,
            status=Booking.Status.THERAPIST_NO_SHOW,
        ).first()
        if first_missed:
            NoShowReport.objects.get_or_create(
                booking=first_missed,
                defaults={"reported_by": first_missed.student.user, "note": "The counsellor did not join the session.", "status": NoShowReport.Status.PENDING},
            )

        created_registrations = 0
        for index, activity in enumerate(Activity.objects.filter(status=Activity.Status.PUBLISHED).order_by("starts_at")[:5]):
            student = students[index % len(students)]
            registration, was_created = ActivityRegistration.objects.get_or_create(
                activity=activity,
                student=student,
                defaults={"status": ActivityRegistration.Status.ATTENDED if index == 0 else ActivityRegistration.Status.REGISTERED},
            )
            if was_created:
                created_registrations += 1
                if activity.fee_kes and registration.status == ActivityRegistration.Status.REGISTERED:
                    Payment.objects.get_or_create(
                        registration=registration,
                        reference=f"demo_activity_{registration.id.hex}",
                        defaults={
                            "amount": activity.fee_kes,
                            "status": Payment.Status.SUCCEEDED,
                            "paid_at": now - timedelta(days=7),
                        },
                    )

        self.stdout.write(self.style.SUCCESS(
            f"Demo seed ready: {len(students)} students, {created_bookings} bookings, "
            f"{created_registrations} activity registrations."
        ))
        self.stdout.write("Student login password: changeme123")
        if therapist:
            self.stdout.write(f"Therapist login: {therapist.user.email} / changeme123")

    @transaction.atomic
    def _clear(self):
        demo_students = User.objects.filter(email__in=[row[0] for row in DEMO_STUDENTS])
        demo_profiles = StudentProfile.objects.filter(user__in=demo_students)

        demo_bookings = Booking.objects.filter(student__in=demo_profiles)
        NoShowReport.objects.filter(booking__in=demo_bookings).delete()
        Payout.objects.filter(booking__in=demo_bookings).delete()
        Payment.objects.filter(booking__in=demo_bookings).delete()
        demo_bookings.delete()

        demo_registrations = ActivityRegistration.objects.filter(
            student__in=demo_profiles,
            activity__title__in=[
                "Sunrise Campus Walk", "Picnic on the Lawn", "Share the Load Circle",
                "Yoga and Stretch on the Field", "Open Mic and Music Circle",
                "Paint to Unwind", "Ngong Hills Day Hike", "Karura Forest Picnic Day",
                "Lake Naivasha Wellbeing Trip", "Reading Club: Short Stories",
            ],
        )
        Payment.objects.filter(registration__in=demo_registrations).delete()
        demo_registrations.delete()

        demo_profiles.delete()
        demo_students.delete()
        self.stdout.write(self.style.SUCCESS("Removed demo students and their demo bookings/registrations/payments."))

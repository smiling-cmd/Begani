"""Fill a development database with believable demo data for the final-year presentation.

    python manage.py seed_demo            # add the demo data (skips if it is already there)
    python manage.py seed_demo --reset    # remove the demo data first, then add it again

Everything is tagged with @begani.test addresses so it never mixes with real accounts. It refuses to
run unless DEBUG is on (or --force) because it creates accounts with a known password.
Counsellors and activities come from the existing seed_therapists and seed_activities commands.
Payments are written straight to the tables (no Paystack calls) and no ledger rows are created.
"""
import random
from datetime import timedelta

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import ClassGroup, StudentProfile, University, User
from activities.models import Activity, ActivityRegistration
from bookings.models import Booking, NoShowReport
from counsellors.models import AvailabilitySlot, TherapistProfile, TherapistReport
from payments.models import Payment, Payout, Refund
from wellbeing.models import MoodCheckin

DEMO_DOMAIN = "@begani.test"
DEMO_PASSWORD = "Demo-Pass-2026"
STUDENT_COUNT = 14
COMMISSION = 10

S = Booking.Status
# status, weight, paid?, how it ends up financially
BOOKING_MIX = [
    (S.COMPLETED, 10, "payout"),
    (S.CONFIRMED, 3, "paid"),
    (S.REQUESTED, 2, None),
    (S.DECLINED, 1, None),
    (S.EXPIRED, 1, None),
    (S.CANCELLED_BY_STUDENT, 2, "refund"),
    (S.CANCELLED_BY_THERAPIST, 1, "refund"),
    (S.THERAPIST_NO_SHOW, 2, "refund"),
]


class Command(BaseCommand):
    help = "Add (or --reset and re-add) demo students, bookings, payments, activities and reports."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete the demo data first.")
        parser.add_argument("--force", action="store_true", help="Allow running with DEBUG off.")
        parser.add_argument("--seed", type=int, default=2026, help="Random seed, so the data is repeatable.")

    def handle(self, *args, reset=False, force=False, seed=2026, **options):
        if not (settings.DEBUG or force):
            raise CommandError("seed_demo creates accounts with a known password, so it only runs with DEBUG on. Use --force to override.")
        if reset:
            self.wipe()
        if User.objects.filter(email__endswith=DEMO_DOMAIN, role=User.Role.STUDENT).exists():
            self.stdout.write("Demo data is already there. Use --reset to rebuild it.")
            return

        rng = random.Random(seed)
        call_command("seed_therapists", verbosity=0)
        call_command("seed_activities", verbosity=0)
        with transaction.atomic():
            admin = self.make_admin()
            students = self.make_students()
            therapists = list(TherapistProfile.objects.filter(status=TherapistProfile.Status.APPROVED))
            if not therapists:
                raise CommandError("No approved counsellors. Run seed_therapists first.")
            bookings = self.make_bookings(rng, students, therapists)
            self.make_no_show_reports(rng, bookings, admin)
            self.make_activity_data(rng, students)
            self.make_therapist_reports(rng, students, therapists)
            self.make_moods(rng, students)
        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready: {len(students)} students, {len(bookings)} bookings. "
            f"Sign in with demo.admin{DEMO_DOMAIN} or demo.student1{DEMO_DOMAIN}, password {DEMO_PASSWORD}"
        ))

    # ---- people ----
    def make_admin(self):
        admin, created = User.objects.get_or_create(
            email=f"demo.admin{DEMO_DOMAIN}",
            defaults=dict(role=User.Role.ADMIN, is_active=True, is_staff=True, full_name="Demo Admin", email_verified_at=timezone.now()),
        )
        if created:
            admin.set_password(DEMO_PASSWORD)
            admin.save()
        return admin

    def make_students(self):
        university, _ = University.objects.get_or_create(email_domain="jkuat.ac.ke", defaults={"name": "JKUAT"})
        groups = [ClassGroup.objects.get_or_create(university=university, name=name)[0] for name in ("BBIT Year 1", "BBIT Year 3", "Computer Science Year 2")]
        names = ["Amina", "Brian", "Cynthia", "Daniel", "Esther", "Felix", "Grace", "Hassan", "Irene", "James", "Kevin", "Lucy", "Mark", "Naomi"]
        students = []
        for number in range(1, STUDENT_COUNT + 1):
            joined = timezone.now() - timedelta(days=60 - number * 4)
            user = User.objects.create_user(
                email=f"demo.student{number}{DEMO_DOMAIN}", password=DEMO_PASSWORD, role=User.Role.STUDENT,
                is_active=True, full_name=names[number - 1], email_verified_at=joined, date_joined=joined,
            )
            students.append(StudentProfile.objects.create(
                user=user, alias=f"DemoStudent{number}", class_group=groups[number % len(groups)], preferred_name=names[number - 1],
            ))
        return students

    # ---- bookings and money ----
    def make_bookings(self, rng, students, therapists):
        statuses = [s for s, weight, _ in BOOKING_MIX for _ in range(weight)]
        flow = {s: how for s, _, how in BOOKING_MIX}
        made, number = [], 0
        for index in range(46):
            therapist = rng.choice(therapists)
            student = students[index % len(students)]
            status = rng.choice(statuses)
            days_ago = rng.randint(1, 55)
            if status in (S.CONFIRMED, S.REQUESTED):
                starts = timezone.now() + timedelta(days=rng.randint(1, 10), hours=rng.randint(0, 6))
                requested = timezone.now() - timedelta(hours=rng.randint(2, 30))
            else:
                starts = timezone.now() - timedelta(days=days_ago, hours=rng.randint(0, 6))
                requested = starts - timedelta(days=rng.randint(2, 5))
            starts = starts.replace(minute=0, second=0, microsecond=0)
            fee = therapist.fee_kes or 0
            slot = AvailabilitySlot.objects.create(
                therapist=therapist, starts_at=starts, ends_at=starts + timedelta(minutes=therapist.session_length_minutes or 50),
                status=AvailabilitySlot.Status.BOOKED if status in (S.CONFIRMED, S.REQUESTED, S.COMPLETED) else AvailabilitySlot.Status.OPEN,
            )
            booking = Booking.objects.create(
                student=student, therapist=therapist, slot=slot, starts_at=starts, status=status, fee_kes_snapshot=fee,
                requested_at=requested, confirm_by=requested + timedelta(hours=48),
                confirmed_at=requested + timedelta(hours=5) if status not in (S.REQUESTED, S.DECLINED, S.EXPIRED) else None,
                completed_at=starts + timedelta(hours=1) if status == S.COMPLETED else None,
            )
            Booking.objects.filter(pk=booking.pk).update(requested_at=requested)
            made.append(booking)
            how = flow[status]
            if fee and how:
                number += 1
                self.make_money(booking, how, number, requested, starts)
        return made

    def make_money(self, booking, how, number, requested, starts):
        payment = Payment.objects.create(
            booking=booking, amount=booking.fee_kes_snapshot, status=Payment.Status.SUCCEEDED, provider="paystack",
            reference=f"demo-pay-{number:04d}", paid_at=requested + timedelta(hours=8), mpesa_receipt=f"DEMO{number:05d}",
        )
        Payment.objects.filter(pk=payment.pk).update(initiated_at=requested + timedelta(hours=7))
        if how == "payout":
            commission = booking.fee_kes_snapshot * COMMISSION // 100
            paid = number % 3 != 0
            Payout.objects.create(
                booking=booking, gross_kes=booking.fee_kes_snapshot, commission_rate_percent=COMMISSION, commission_kes=commission,
                net_kes=booking.fee_kes_snapshot - commission,
                status=Payout.Status.PAID if paid else Payout.Status.PENDING,
                paid_at=starts + timedelta(days=1) if paid else None, mpesa_reference=f"DEMOPAYOUT{number:04d}" if paid else "",
            )
        elif how == "paid":
            Payout.objects.create(
                booking=booking, gross_kes=booking.fee_kes_snapshot, commission_rate_percent=COMMISSION,
                commission_kes=booking.fee_kes_snapshot * COMMISSION // 100,
                net_kes=booking.fee_kes_snapshot - booking.fee_kes_snapshot * COMMISSION // 100,
            )
        elif how == "refund":
            Refund.objects.create(
                booking=booking, payment=payment, amount=booking.fee_kes_snapshot, reason="Demo refund",
                status=Refund.Status.SUCCEEDED if number % 4 else Refund.Status.PENDING,
                completed_at=requested + timedelta(days=1) if number % 4 else None,
            )

    def make_no_show_reports(self, rng, bookings, admin):
        for booking in [b for b in bookings if b.status == S.THERAPIST_NO_SHOW]:
            decision = rng.choice([NoShowReport.Status.PENDING, NoShowReport.Status.UPHELD, NoShowReport.Status.UPHELD, NoShowReport.Status.DISMISSED])
            report = NoShowReport.objects.create(
                booking=booking, reported_by=booking.student.user, note="Waited 15 minutes and nobody joined.", status=decision,
                reviewed_by=None if decision == NoShowReport.Status.PENDING else admin,
                reviewed_at=None if decision == NoShowReport.Status.PENDING else booking.starts_at + timedelta(days=1),
            )
            NoShowReport.objects.filter(pk=report.pk).update(created_at=booking.starts_at + timedelta(hours=2))

    # ---- activities, reports, moods ----
    def make_activity_data(self, rng, students):
        for activity in Activity.objects.filter(status=Activity.Status.PUBLISHED):
            for student in rng.sample(students, k=min(len(students), rng.randint(3, 9))):
                ActivityRegistration.objects.get_or_create(
                    activity=activity, student=student,
                    defaults=dict(status=ActivityRegistration.Status.REGISTERED, registered_at=timezone.now() - timedelta(days=rng.randint(0, 20))),
                )
        past, _ = Activity.objects.get_or_create(
            title="Demo: Last month's Share the Load Circle",
            defaults=dict(type=Activity.Type.GROUP_TALK, starts_at=timezone.now() - timedelta(days=18), location_text="Counselling centre, JKUAT",
                          capacity=25, fee_kes=0, status=Activity.Status.COMPLETED, description="A past session, for the reports."),
        )
        for student in students[:9]:
            ActivityRegistration.objects.get_or_create(
                activity=past, student=student,
                defaults=dict(status=ActivityRegistration.Status.ATTENDED if rng.random() > 0.2 else ActivityRegistration.Status.NO_SHOW,
                              registered_at=timezone.now() - timedelta(days=25)),
            )

    def make_therapist_reports(self, rng, students, therapists):
        reasons = ["Session started late and felt rushed.", "Advice felt dismissive of my situation.", "Great counsellor but the reminder never arrived."]
        for index, reason in enumerate(reasons):
            TherapistReport.objects.create(
                therapist=therapists[index % len(therapists)], reporter_student=students[index], reason=reason,
                status=[TherapistReport.Status.OPEN, TherapistReport.Status.DISMISSED, TherapistReport.Status.ACTIONED][index],
            )

    def make_moods(self, rng, students):
        for student in students:
            for days_ago in range(0, 30, rng.randint(1, 3)):
                checked = timezone.now() - timedelta(days=days_ago, hours=rng.randint(0, 10))
                mood = MoodCheckin.objects.create(student=student, score=rng.randint(3, 9))
                MoodCheckin.objects.filter(pk=mood.pk).update(checked_in_at=checked)

    # ---- cleanup ----
    def wipe(self):
        demo_users = User.objects.filter(email__endswith=DEMO_DOMAIN)
        students = StudentProfile.objects.filter(user__in=demo_users)
        bookings = Booking.objects.filter(student__in=students)
        with transaction.atomic():
            NoShowReport.objects.filter(booking__in=bookings).delete()
            Refund.objects.filter(booking__in=bookings).delete()
            Payout.objects.filter(booking__in=bookings).delete()
            Payment.objects.filter(booking__in=bookings).delete()
            slot_ids = list(bookings.values_list("slot_id", flat=True))
            bookings.delete()
            AvailabilitySlot.objects.filter(pk__in=slot_ids).delete()
            ActivityRegistration.objects.filter(student__in=students).delete()
            Activity.objects.filter(title__startswith="Demo: ").delete()
            TherapistReport.objects.filter(reporter_student__in=students).delete()
            demo_users.delete()
        self.stdout.write("Removed the old demo data.")

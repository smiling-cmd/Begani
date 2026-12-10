
import csv
from datetime import datetime, time
from io import StringIO

from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.views import APIView

from accounts.models import StudentProfile, User
from accounts.permissions import IsUniversityAdmin
from activities.models import Activity, ActivityRegistration
from administration.audit import log_admin_action
from bookings.models import Booking, NoShowReport
from counsellors.models import TherapistProfile, TherapistReport
from payments.models import LedgerEntry, Payment, Payout, Refund


class CsvRenderer(BaseRenderer):
    media_type = "text/csv"
    format = "csv"
    charset = "utf-8"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return b""


class AdminReportView(APIView):
    permission_classes = [IsUniversityAdmin]
    renderer_classes = [JSONRenderer, CsvRenderer]

    def get(self, request):
        start, end, error = self._date_range(request)
        if error:
            return Response({"error": error}, status=400)

        start_dt = timezone.make_aware(datetime.combine(start, time.min))
        end_dt = timezone.make_aware(datetime.combine(end, time.max))

        bookings = Booking.objects.filter(requested_at__gte=start_dt, requested_at__lte=end_dt)
        payments = Payment.objects.filter(initiated_at__gte=start_dt, initiated_at__lte=end_dt)
        refunds = Refund.objects.filter(requested_at__gte=start_dt, requested_at__lte=end_dt)
        payouts = Payout.objects.filter(booking__requested_at__gte=start_dt, booking__requested_at__lte=end_dt)
        activities = Activity.objects.filter(created_at__gte=start_dt, created_at__lte=end_dt)
        registrations = ActivityRegistration.objects.filter(registered_at__gte=start_dt, registered_at__lte=end_dt)
        no_shows = NoShowReport.objects.filter(created_at__gte=start_dt, created_at__lte=end_dt)

        booking_statuses = dict(
            bookings.values("status").annotate(count=Count("id")).values_list("status", "count")
        )
        no_show_statuses = dict(
            no_shows.values("status").annotate(count=Count("id")).values_list("status", "count")
        )
        therapist_statuses = dict(
            TherapistProfile.objects.values("status").annotate(count=Count("id")).values_list("status", "count")
        )
        activity_statuses = dict(
            activities.values("status").annotate(count=Count("id")).values_list("status", "count")
        )

        report = {
            "period": {"start": start.isoformat(), "end": end.isoformat()},
            "users": {
                "students": StudentProfile.objects.filter(user__date_joined__gte=start_dt, user__date_joined__lte=end_dt).count(),
                "active_students": StudentProfile.objects.filter(user__date_joined__gte=start_dt, user__date_joined__lte=end_dt, user__is_active=True).count(),
                "therapists": TherapistProfile.objects.count(),
            },
            "therapists_by_status": therapist_statuses,
            "therapist_reports": {
                "open": TherapistReport.objects.filter(status=TherapistReport.Status.OPEN).count(),
                "actioned": TherapistReport.objects.filter(status=TherapistReport.Status.ACTIONED).count(),
                "dismissed": TherapistReport.objects.filter(status=TherapistReport.Status.DISMISSED).count(),
            },
            "bookings": {
                "total": bookings.count(),
                "by_status": booking_statuses,
            },
            "no_shows": {
                "total": no_shows.count(),
                "by_status": no_show_statuses,
            },
            "activities": {
                "created": activities.count(),
                "by_status": activity_statuses,
                "registrations": registrations.count(),
                "attendees": registrations.filter(status=ActivityRegistration.Status.ATTENDED).count(),
            },
            "payments": {
                "total": payments.count(),
                "succeeded": payments.filter(status=Payment.Status.SUCCEEDED).count(),
                "succeeded_kes": payments.filter(status=Payment.Status.SUCCEEDED).aggregate(total=Sum("amount"))["total"] or 0,
            },
            "refunds": {
                "count": refunds.count(),
                "succeeded_kes": refunds.filter(status=Refund.Status.SUCCEEDED).aggregate(total=Sum("amount"))["total"] or 0,
            },
            "payouts": {
                "count": payouts.count(),
                "paid_kes": payouts.filter(status=Payout.Status.PAID).aggregate(total=Sum("net_kes"))["total"] or 0,
            },
        }

        log_admin_action(request, "report.generate", "AdminReport", f"{start.isoformat()}_{end.isoformat()}")

        if str(request.query_params.get("format", "")).lower() == "csv":
            return self._csv_response(report)
        return Response(report)

    @staticmethod
    def _date_range(request):
        today = timezone.localdate()
        start_value = request.query_params.get("start")
        end_value = request.query_params.get("end")
        try:
            start = datetime.strptime(start_value, "%Y-%m-%d").date() if start_value else today.replace(day=1)
            end = datetime.strptime(end_value, "%Y-%m-%d").date() if end_value else today
        except ValueError:
            return None, None, "Use YYYY-MM-DD for start and end dates."
        if start > end:
            return None, None, "Start date must be on or before end date."
        return start, end, None

    @staticmethod
    def _csv_response(report):
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(["Begani Admin Report", report["period"]["start"], report["period"]["end"]])
        writer.writerow([])

        def add_section(title, rows):
            writer.writerow([title])
            writer.writerow(["Metric", "Value"])
            for metric, value in rows:
                writer.writerow([metric, value])
            writer.writerow([])

        add_section("Overview", [
            ("Students joined", report["users"]["students"]),
            ("Active students joined", report["users"]["active_students"]),
            ("Therapists", report["users"]["therapists"]),
            ("Bookings", report["bookings"]["total"]),
            ("No-show reports", report["no_shows"]["total"]),
            ("Activities created", report["activities"]["created"]),
            ("Activity registrations", report["activities"]["registrations"]),
            ("Payments succeeded (KES)", report["payments"]["succeeded_kes"]),
            ("Refunds succeeded (KES)", report["refunds"]["succeeded_kes"]),
            ("Payouts paid (KES)", report["payouts"]["paid_kes"]),
        ])
        add_section("Booking statuses", list(report["bookings"]["by_status"].items()))
        add_section("No-show statuses", list(report["no_shows"]["by_status"].items()))
        add_section("Therapist statuses", list(report["therapists_by_status"].items()))
        add_section("Activity statuses", list(report["activities"]["by_status"].items()))

        response = HttpResponse(output.getvalue(), content_type="text/csv")
        response["Content-Disposition"] = (
            f'attachment; filename="begani-admin-report-{report["period"]["start"]}-to-{report["period"]["end"]}.csv"'
        )
        return response


class AdminReportCsvView(APIView):
    permission_classes = [IsUniversityAdmin]

    def get(self, request):
        response = AdminReportView().get(request)
        if getattr(response, "status_code", 200) != 200:
            return response
        return AdminReportView._csv_response(response.data)


class RunScheduledJobsView(APIView):
    """Lets a free scheduler (GitHub Actions) run the timed jobs on hosts without cron.

    Protected by the CRON_SECRET environment variable, sent as `Authorization: Bearer <secret>`.
    Without CRON_SECRET set the endpoint is off.
    """

    permission_classes = []
    authentication_classes = []
    throttle_classes = []

    def post(self, request):
        import hmac
        from django.conf import settings
        from . import jobs

        secret = getattr(settings, "CRON_SECRET", "")
        sent = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not secret or not hmac.compare_digest(sent, secret):
            return Response(status=404)
        return Response(jobs.run_all())

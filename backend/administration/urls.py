from django.urls import path

from .views import AdminReportCsvView, AdminReportView

urlpatterns = [
    path("reports/", AdminReportView.as_view(), name="admin-report"),
    path("reports/csv/", AdminReportCsvView.as_view(), name="admin-report-csv"),
]

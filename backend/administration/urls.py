from django.urls import path

from .user_views import AdminCounsellorCreateView, AdminUserActiveView, AdminUserDetailView, AdminUserListView
from .views import AdminReportCsvView, AdminReportView, RunScheduledJobsView

urlpatterns = [
    path("jobs/run/", RunScheduledJobsView.as_view(), name="run-jobs"),
    path("users/counsellors/", AdminCounsellorCreateView.as_view(), name="admin-counsellor-create"),
    path("users/", AdminUserListView.as_view(), name="admin-users"),
    path("users/<uuid:pk>/", AdminUserDetailView.as_view(), name="admin-user-detail"),
    path("users/<uuid:pk>/active/", AdminUserActiveView.as_view(), name="admin-user-active"),
    path("reports/", AdminReportView.as_view(), name="admin-report"),
    path("reports/csv/", AdminReportCsvView.as_view(), name="admin-report-csv"),
]

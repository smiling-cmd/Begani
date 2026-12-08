from django.urls import path

from .user_views import AdminUserActiveView, AdminUserDetailView, AdminUserListView
from .views import AdminReportCsvView, AdminReportView

urlpatterns = [
    path("users/", AdminUserListView.as_view(), name="admin-users"),
    path("users/<uuid:pk>/", AdminUserDetailView.as_view(), name="admin-user-detail"),
    path("users/<uuid:pk>/active/", AdminUserActiveView.as_view(), name="admin-user-active"),
    path("reports/", AdminReportView.as_view(), name="admin-report"),
    path("reports/csv/", AdminReportCsvView.as_view(), name="admin-report-csv"),
]

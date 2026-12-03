from django.urls import path
from .views import (
    AdminNoShowListView,
    AdminNoShowReviewView,
    ReportNoShowView,
    BookingCreateView,
    BookingStatusUpdateView,
    StudentAppointmentListView,
    StudentBookingCancelView,
    StudentBookingListView,
    TherapistBookingListView,
    TherapistInsightsView,
)

urlpatterns = [
    path('create/', BookingCreateView.as_view(), name='booking-create'),
    path('my/', StudentBookingListView.as_view(), name='student-booking-list'),
    path('appointments/', StudentAppointmentListView.as_view(), name='student-appointment-list'),
    path('<uuid:pk>/cancel/', StudentBookingCancelView.as_view(), name='student-booking-cancel'),
    path('therapist-list/', TherapistBookingListView.as_view(), name='therapist-booking-list'),
    path('insights/', TherapistInsightsView.as_view(), name='therapist-insights'),
    path('<uuid:pk>/report-no-show/', ReportNoShowView.as_view(), name='report-no-show'),
    path('admin/no-shows/', AdminNoShowListView.as_view(), name='admin-no-show-list'),
    path('admin/no-shows/<uuid:pk>/review/', AdminNoShowReviewView.as_view(), name='admin-no-show-review'),
    path('<uuid:pk>/status/', BookingStatusUpdateView.as_view(), name='booking-status-update'),
]
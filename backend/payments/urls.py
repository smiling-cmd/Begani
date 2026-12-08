from django.urls import path

from .admin_views import AdminPayoutListView, AdminPayoutMarkPaidView, AdminRefundCompleteView, AdminRefundListView
from .views import (
    BookingPayView,
    PaymentStatusView,
    PayoutAccountView,
    DarajaCallbackView,
    RegistrationPayView,
    TherapistEarningsView,
)

urlpatterns = [
    path("earnings/", TherapistEarningsView.as_view(), name="therapist-earnings"),
    path("booking/<uuid:pk>/pay/", BookingPayView.as_view(), name="booking-pay"),
    path("registration/<uuid:pk>/pay/", RegistrationPayView.as_view(), name="registration-pay"),
    path("payout-account/", PayoutAccountView.as_view(), name="payout-account"),
    path("daraja/callback/", DarajaCallbackView.as_view(), name="daraja-callback"),
    path("admin/refunds/", AdminRefundListView.as_view(), name="admin-refunds"),
    path("admin/refunds/<uuid:pk>/complete/", AdminRefundCompleteView.as_view(), name="admin-refund-complete"),
    path("admin/payouts/", AdminPayoutListView.as_view(), name="admin-payouts"),
    path("admin/payouts/<uuid:pk>/mark-paid/", AdminPayoutMarkPaidView.as_view(), name="admin-payout-paid"),
    path("<uuid:pk>/", PaymentStatusView.as_view(), name="payment-status"),
]

from django.urls import path

from .admin_views import (
    AdminPayoutListView,
    AdminPayoutConfigurationView,
    AdminPayoutMarkPaidView,
    AdminPayoutRetryView,
    AdminReceivedPaymentsView,
    AdminRefundCompleteView,
    AdminRefundListView,
)
from .views import (
    BookingPayView,
    DarajaB2CResultView,
    DarajaB2CTimeoutView,
    DarajaCallbackView,
    PaymentStatusView,
    PayoutAccountView,
    RegistrationPayView,
    TherapistEarningsView,
)

urlpatterns = [
    path("earnings/", TherapistEarningsView.as_view(), name="therapist-earnings"),
    path("booking/<uuid:pk>/pay/", BookingPayView.as_view(), name="booking-pay"),
    path("registration/<uuid:pk>/pay/", RegistrationPayView.as_view(), name="registration-pay"),
    path("payout-account/", PayoutAccountView.as_view(), name="payout-account"),
    path("daraja/callback/<str:secret>/", DarajaCallbackView.as_view(), name="daraja-callback"),
    path("daraja/b2c/result/<str:secret>/", DarajaB2CResultView.as_view(), name="daraja-b2c-result"),
    path("daraja/b2c/timeout/<str:secret>/", DarajaB2CTimeoutView.as_view(), name="daraja-b2c-timeout"),
    path("admin/refunds/", AdminRefundListView.as_view(), name="admin-refunds"),
    path("admin/refunds/<uuid:pk>/complete/", AdminRefundCompleteView.as_view(), name="admin-refund-complete"),
    path("admin/received/", AdminReceivedPaymentsView.as_view(), name="admin-received-payments"),
    path("admin/payouts/", AdminPayoutListView.as_view(), name="admin-payouts"),
    path("admin/payouts/configuration/", AdminPayoutConfigurationView.as_view(), name="admin-payout-configuration"),
    path("admin/payouts/<uuid:pk>/retry/", AdminPayoutRetryView.as_view(), name="admin-payout-retry"),
    path("admin/payouts/<uuid:pk>/mark-paid/", AdminPayoutMarkPaidView.as_view(), name="admin-payout-paid"),
    path("<uuid:pk>/", PaymentStatusView.as_view(), name="payment-status"),
]

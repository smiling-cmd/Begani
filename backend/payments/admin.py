from django.contrib import admin, messages
from django.db import transaction
from django.utils import timezone

from . import services
from .models import LedgerEntry, Payment, Payout, PlatformSetting, Refund, TherapistPayoutAccount


@admin.register(PlatformSetting)
class PlatformSettingAdmin(admin.ModelAdmin):
    list_display = ("key", "value", "updated_at")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("reference", "amount", "status", "phone_masked", "mpesa_receipt", "initiated_at", "paid_at")
    list_filter = ("status", "provider")
    search_fields = ("reference", "mpesa_receipt", "phone_masked")
    date_hierarchy = "initiated_at"


@admin.register(Payout)
class PayoutAdmin(admin.ModelAdmin):
    list_display = ("booking", "therapist", "gross_kes", "commission_kes", "net_kes", "status", "failure_reason", "paid_at")
    list_filter = ("status",)
    search_fields = ("booking__therapist__display_name", "mpesa_reference", "transfer_reference")
    actions = ("mark_paid",)

    @admin.display(description="Therapist")
    def therapist(self, obj):
        return obj.booking.therapist

    @admin.action(description="Mark as paid manually (you sent the M-Pesa yourself)")
    def mark_paid(self, request, queryset):
        done = 0
        with transaction.atomic():
            for payout in queryset.select_for_update().exclude(status=Payout.Status.PAID):
                services.mark_payout_paid(payout)
                done += 1
        self.message_user(request, f"{done} payout(s) marked as paid.", messages.SUCCESS)


@admin.register(TherapistPayoutAccount)
class TherapistPayoutAccountAdmin(admin.ModelAdmin):
    list_display = ("therapist", "account_name", "updated_at")
    exclude = ("phone",)  # encrypted; deliberately not shown in admin


@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    list_display = ("payment", "amount", "reason", "status", "requested_at", "completed_at")
    list_filter = ("status",)
    actions = ("mark_refunded",)

    @admin.action(description="Mark selected refunds as refunded (after sending the money back)")
    def mark_refunded(self, request, queryset):
        # Prefer the admin portal page: it records the M-Pesa code and notifies the student.
        self.message_user(request, "Please use the Payments page in the admin portal so the M-Pesa code is recorded.", messages.WARNING)


@admin.register(LedgerEntry)
class LedgerEntryAdmin(admin.ModelAdmin):
    list_display = ("type", "amount", "booking", "registration", "created_at")
    list_filter = ("type",)

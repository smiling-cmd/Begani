from django.contrib import admin, messages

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
    list_display = ("booking", "therapist", "gross_kes", "commission_kes", "net_kes", "status", "paid_at")
    list_filter = ("status",)
    search_fields = ("booking__therapist__display_name", "mpesa_reference")
    # Paying a counsellor is done on the Payments page of the admin portal, which records the M-Pesa code.

    @admin.display(description="Therapist")
    def therapist(self, obj):
        return obj.booking.therapist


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

from rest_framework import serializers
from django.utils import timezone
from django.db import transaction
from datetime import timedelta
from .models import Booking
from counsellors.models import AvailabilitySlot

class BookingCreateSerializer(serializers.ModelSerializer):
    slot_id = serializers.UUIDField(write_only=True)

    class Meta:
        model = Booking
        fields = ('id', 'slot_id', 'starts_at', 'status', 'fee_kes_snapshot')
        read_only_fields = ('id', 'starts_at', 'status', 'fee_kes_snapshot')

    def create(self, validated_data):
        slot_id = validated_data.pop('slot_id')
        student_profile = getattr(self.context['request'].user, 'student_profile', None)
        if not student_profile:
            raise serializers.ValidationError({"error": "Only students can book sessions."})

        with transaction.atomic():
            try:
                slot = AvailabilitySlot.objects.select_for_update().get(id=slot_id)
            except AvailabilitySlot.DoesNotExist:
                raise serializers.ValidationError({"error": "Slot not found."})

            if slot.status != AvailabilitySlot.Status.OPEN:
                raise serializers.ValidationError({"error": "This slot is already booked."})
            if slot.starts_at <= timezone.now():
                raise serializers.ValidationError({"error": "This session time has already passed."})

            # Guard against stale slot status if an earlier booking left it open.
            if Booking.objects.filter(
                slot=slot,
                status__in=[Booking.Status.REQUESTED, Booking.Status.CONFIRMED],
            ).exists():
                raise serializers.ValidationError({"error": "This slot is already booked."})

            booking = Booking.objects.create(
                student=student_profile,
                therapist=slot.therapist,
                slot=slot,
                starts_at=slot.starts_at,
                status=Booking.Status.REQUESTED,
                fee_kes_snapshot=slot.therapist.fee_kes or 0,
                confirm_by=timezone.now() + timedelta(hours=48),
            )

            slot.status = AvailabilitySlot.Status.BOOKED
            slot.save(update_fields=['status'])

            from notifications.models import Notification
            Notification.objects.create(
                user=booking.therapist.user,
                type="booking_requested",
                body=f"A student requested a session on {booking._when()}. Please confirm or decline within 48 hours.",
            )

        return booking

class TherapistBookingSerializer(serializers.ModelSerializer):
    student_alias = serializers.CharField(source='student.alias', read_only=True)
    slot_time = serializers.DateTimeField(source='starts_at', read_only=True)
    payment_status = serializers.SerializerMethodField()

    def get_payment_status(self, obj):
        from payments.services import payment_status_for
        return payment_status_for(obj, obj.fee_kes_snapshot)

    class Meta:
        model = Booking
        fields = ('id', 'student_alias', 'slot_time', 'status', 'fee_kes_snapshot', 'is_priority', 'payment_status')

class StudentBookingSerializer(serializers.ModelSerializer):
    therapist_name = serializers.SerializerMethodField()
    duration_minutes = serializers.IntegerField(
        source='therapist.session_length_minutes',
        read_only=True,
    )

    class Meta:
        model = Booking
        fields = ('id', 'starts_at', 'status', 'therapist_name', 'duration_minutes')
        read_only_fields = fields

    def get_therapist_name(self, obj):
        user = getattr(obj.therapist, 'user', None)
        name = (getattr(user, 'full_name', '') or '').strip()
        return name or 'Your counsellor'


class StudentAppointmentSerializer(serializers.ModelSerializer):
    """Full appointment history for the student's Appointments page."""

    therapist_id = serializers.UUIDField(source='therapist.id', read_only=True)
    therapist_name = serializers.SerializerMethodField()
    therapist_title = serializers.CharField(source='therapist.title', read_only=True)
    duration_minutes = serializers.IntegerField(source='therapist.session_length_minutes', read_only=True)
    format = serializers.CharField(source='therapist.format', read_only=True)
    payment_status = serializers.SerializerMethodField()
    can_report_no_show = serializers.SerializerMethodField()
    no_show_report_status = serializers.SerializerMethodField()

    def get_payment_status(self, obj):
        from payments.services import payment_status_for
        return payment_status_for(obj, obj.fee_kes_snapshot)

    def get_can_report_no_show(self, obj):
        from .noshow import can_report
        return can_report(obj)

    def get_no_show_report_status(self, obj):
        report = getattr(obj, 'no_show_report', None)
        return report.status if report else None

    class Meta:
        model = Booking
        fields = (
            'id', 'starts_at', 'status', 'confirm_by', 'fee_kes_snapshot', 'payment_status',
            'can_report_no_show', 'no_show_report_status',
            'therapist_id', 'therapist_name', 'therapist_title', 'duration_minutes', 'format',
        )
        read_only_fields = fields

    def get_therapist_name(self, obj):
        user = getattr(obj.therapist, 'user', None)
        name = (getattr(user, 'full_name', '') or '').strip() or (obj.therapist.display_name or '').strip()
        return name or 'Your counsellor'


class AdminNoShowSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField()
    created_at = serializers.DateTimeField()
    reviewed_at = serializers.DateTimeField()
    admin_note = serializers.CharField()
    note = serializers.CharField()
    booking_id = serializers.UUIDField(source='booking.id')
    starts_at = serializers.DateTimeField(source='booking.starts_at')
    fee_kes = serializers.IntegerField(source='booking.fee_kes_snapshot')
    student_alias = serializers.CharField(source='booking.student.alias')
    therapist_name = serializers.SerializerMethodField()
    therapist_id = serializers.UUIDField(source='booking.therapist.id')
    refund_status = serializers.SerializerMethodField()
    therapist_no_shows_total = serializers.SerializerMethodField()

    def get_therapist_name(self, obj):
        return obj.booking.therapist.display_name

    def get_refund_status(self, obj):
        refund = obj.booking.refunds.first()
        return refund.status if refund else ('not_paid' if obj.booking.fee_kes_snapshot else 'free')

    def get_therapist_no_shows_total(self, obj):
        from .models import NoShowReport
        return NoShowReport.objects.filter(booking__therapist=obj.booking.therapist).count()

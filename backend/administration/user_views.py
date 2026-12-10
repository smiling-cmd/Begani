"""Admin portal: look up students and counsellors, fix their contact details, switch accounts on or off.

Accounts are never hard-deleted: bookings, payments and audit history point at them. Deactivating
blocks sign-in and keeps every record.
"""
import re

from django.db.models import Q
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsUniversityAdmin
from administration.audit import log_admin_action

MANAGED_ROLES = (User.Role.STUDENT, User.Role.THERAPIST)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _row(user):
    student = getattr(user, "student_profile", None)
    therapist = getattr(user, "therapist_profile", None)
    return {
        "id": str(user.id),
        "role": user.role,
        "email": user.email,
        "full_name": user.full_name,
        "phone": user.phone,
        "is_active": user.is_active,
        "email_verified": bool(user.email_verified_at),
        "date_joined": user.date_joined,
        "display_name": (therapist.display_name if therapist else student.alias if student else ""),
    }


def _get_managed(pk):
    return User.objects.filter(pk=pk, role__in=MANAGED_ROLES).first()


class AdminUserListView(APIView):
    permission_classes = [IsUniversityAdmin]

    def get(self, request):
        qs = User.objects.filter(role__in=MANAGED_ROLES).select_related("student_profile", "therapist_profile").order_by("-date_joined")
        role = request.query_params.get("role")
        if role in MANAGED_ROLES:
            qs = qs.filter(role=role)
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(
                Q(email__icontains=q) | Q(full_name__icontains=q) | Q(phone__icontains=q)
                | Q(student_profile__alias__icontains=q) | Q(therapist_profile__display_name__icontains=q)
            )
        return Response([_row(u) for u in qs[:200]])


class AdminUserDetailView(APIView):
    permission_classes = [IsUniversityAdmin]

    def patch(self, request, pk):
        user = _get_managed(pk)
        if user is None:
            return Response({"error": "Account not found."}, status=404)
        errors = {}
        changed = []
        data = request.data
        if "email" in data:
            email = str(data["email"]).strip().lower()
            if not EMAIL_RE.match(email):
                errors["email"] = "Enter a valid email address."
            elif User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
                errors["email"] = "Another account already uses this email."
            elif email != user.email:
                user.email = email
                changed.append("email")
        if "phone" in data:
            phone = re.sub(r"[\s-]", "", str(data["phone"]))
            if phone and not re.fullmatch(r"\+?\d{9,15}", phone):
                errors["phone"] = "Enter a valid phone number, e.g. 0712345678."
            elif phone != user.phone:
                user.phone = phone
                changed.append("phone")
        if "full_name" in data:
            name = str(data["full_name"]).strip()[:150]
            if name != user.full_name:
                user.full_name = name
                changed.append("full_name")
        if errors:
            return Response(errors, status=400)
        if changed:
            user.save(update_fields=changed)
            log_admin_action(request, "user_updated:" + ",".join(changed), "user", user.pk)
        return Response(_row(user))


class AdminUserActiveView(APIView):
    permission_classes = [IsUniversityAdmin]

    def post(self, request, pk):
        user = _get_managed(pk)
        if user is None:
            return Response({"error": "Account not found."}, status=404)
        active = bool(request.data.get("is_active"))
        if user.is_active != active:
            user.is_active = active
            user.save(update_fields=["is_active"])
            log_admin_action(request, "user_activated" if active else "user_deactivated", "user", user.pk)
        return Response(_row(user))


class AdminCounsellorCreateView(APIView):
    """Admin adds a counsellor directly. The account is switched on and approved, and the counsellor
    gets an email with a link to choose their own password (nobody else ever sees it)."""

    permission_classes = [IsUniversityAdmin]

    def post(self, request):
        from django.conf import settings
        from django.contrib.auth.tokens import default_token_generator
        from django.core.mail import send_mail
        from django.db import transaction
        from django.utils import timezone
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode

        from counsellors.models import TherapistProfile

        d = request.data
        email = str(d.get("email", "")).strip().lower()
        full_name = str(d.get("full_name", "")).strip()[:150]
        display_name = (str(d.get("display_name", "")).strip() or full_name)[:100]
        phone = re.sub(r"[\s-]", "", str(d.get("phone", "")))
        ttype = d.get("type", TherapistProfile.Type.PRIVATE)
        category = d.get("category", TherapistProfile.Category.COUNSELLOR)
        fmt = d.get("format", TherapistProfile.Format.BOTH)
        errors = {}
        if not EMAIL_RE.match(email):
            errors["email"] = "Enter a valid email address."
        elif User.objects.filter(email__iexact=email).exists():
            errors["email"] = "Another account already uses this email."
        if not full_name:
            errors["full_name"] = "Enter the counsellor's name."
        if phone and not re.fullmatch(r"\+?\d{9,15}", phone):
            errors["phone"] = "Enter a valid phone number, e.g. 0712345678."
        if ttype not in TherapistProfile.Type.values:
            errors["type"] = "Choose a valid type."
        if category not in TherapistProfile.Category.values:
            errors["category"] = "Choose a valid category."
        if fmt not in TherapistProfile.Format.values:
            errors["format"] = "Choose a valid format."
        fee = None
        if ttype == TherapistProfile.Type.PRIVATE:
            try:
                fee = int(d.get("fee_kes"))
                if fee < 0:
                    raise ValueError
            except (TypeError, ValueError):
                errors["fee_kes"] = "Enter the session fee in KES (0 for free)."
        if errors:
            return Response(errors, status=400)

        with transaction.atomic():
            user = User.objects.create_user(
                email=email, password=None, role=User.Role.THERAPIST, full_name=full_name, phone=phone,
                is_active=True, email_verified_at=timezone.now(),
            )
            user.set_unusable_password()
            user.save(update_fields=["password"])
            TherapistProfile.objects.create(
                user=user, type=ttype, category=category, display_name=display_name, format=fmt, fee_kes=fee,
                location_text=str(d.get("location_text", "")).strip()[:255], status=TherapistProfile.Status.APPROVED,
            )
        log_admin_action(request, "counsellor_created", "user", user.pk)

        link = f"{settings.FRONTEND_URL}/reset-password/{urlsafe_base64_encode(force_bytes(user.pk))}/{default_token_generator.make_token(user)}"
        try:
            sent = send_mail(
                subject="Your Begani counsellor account",
                message=(
                    f"Hi {full_name.split()[0]},\n\nA Begani account has been created for you. "
                    f"Choose your password with this link:\n\n{link}\n\n"
                    "The link expires, so if it stops working use 'Forgot password' on the sign-in page."
                ),
                from_email=settings.DEFAULT_FROM_EMAIL, recipient_list=[email],
            ) > 0
        except Exception:
            sent = False
        row = _row(user)
        row["invite_sent"] = sent
        return Response(row, status=201)

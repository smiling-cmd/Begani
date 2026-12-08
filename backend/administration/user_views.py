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
        "alias": student.alias if student else "",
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
        alias_changed = False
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
        if "alias" in data:
            if user.role != User.Role.STUDENT:
                errors["alias"] = "Only student aliases can be changed."
            else:
                student = getattr(user, "student_profile", None)
                if student is None:
                    errors["alias"] = "Student profile not found."
                else:
                    alias = str(data["alias"]).strip()
                    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", alias):
                        errors["alias"] = "Use letters, numbers, periods, underscores, or hyphens; start with a letter or number."
                    elif User.objects.filter(student_profile__alias__iexact=alias).exclude(pk=user.pk).exists():
                        errors["alias"] = "Another student already uses this alias."
                    elif alias != student.alias:
                        student.alias = alias
                        student.save(update_fields=["alias"])
                        alias_changed = True
        if errors:
            return Response(errors, status=400)
        if changed:
            user.save(update_fields=changed)
            log_admin_action(request, "user_updated:" + ",".join(changed), "user", user.pk)
        if alias_changed:
            log_admin_action(request, "student_alias_updated", "user", user.pk)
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

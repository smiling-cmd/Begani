"""Email one-time codes for confirming a new student's address."""
import hashlib
import hmac
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .models import User, VerificationCode

logger = logging.getLogger(__name__)

CODE_LIFETIME = timedelta(minutes=10)
MAX_ATTEMPTS = 5
RESEND_COOLDOWN = timedelta(seconds=60)


def _hash(user, code):
    return hmac.new(settings.SECRET_KEY.encode(), f"{user.pk}:{code}".encode(), hashlib.sha256).hexdigest()


def is_unverified_student(user):
    """Signed up but never confirmed the address. Accounts an admin switched off are not in this group."""
    return bool(user and user.role == User.Role.STUDENT and not user.is_active and user.email_verified_at is None)


def issue_code(user):
    """Create a fresh 6-digit code (older unused ones stop working) and email it. Returns True if the email went out."""
    now = timezone.now()
    VerificationCode.objects.filter(user=user, channel=VerificationCode.Channel.EMAIL, used_at__isnull=True).update(used_at=now)
    code = f"{secrets.randbelow(10**6):06d}"
    VerificationCode.objects.create(
        user=user, channel=VerificationCode.Channel.EMAIL, code_hash=_hash(user, code), expires_at=now + CODE_LIFETIME,
    )
    minutes = int(CODE_LIFETIME.total_seconds() // 60)
    first = user.full_name.split()[0] if user.full_name else ""
    try:
        send_mail(
            subject=f"{code} is your Begani verification code",
            message=(
                f"Hi{' ' + first if first else ''},\n\n"
                f"Your Begani verification code is {code}.\n"
                f"It expires in {minutes} minutes. If you did not create an account, you can ignore this email.\n"
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
        )
        return True
    except Exception:  # the person can ask for another code
        logger.exception("Could not send the verification email to user %s", user.pk)
        return False


def can_resend(user):
    latest = VerificationCode.objects.filter(user=user, channel=VerificationCode.Channel.EMAIL).order_by("-created_at").first()
    return latest is None or timezone.now() - latest.created_at >= RESEND_COOLDOWN


def check_code(user, code):
    """True and the account is switched on if the code is right. Wrong guesses are counted; 5 burn the code."""
    now = timezone.now()
    entry = (
        VerificationCode.objects.filter(user=user, channel=VerificationCode.Channel.EMAIL, used_at__isnull=True, expires_at__gt=now)
        .order_by("-created_at")
        .first()
    )
    if entry is None:
        return False
    entry.attempts += 1
    entry.last_attempt_at = now
    if hmac.compare_digest(entry.code_hash, _hash(user, str(code).strip())):
        entry.used_at = now
        entry.save(update_fields=["attempts", "last_attempt_at", "used_at"])
        user.is_active = True
        user.email_verified_at = now
        user.save(update_fields=["is_active", "email_verified_at"])
        return True
    if entry.attempts >= MAX_ATTEMPTS:
        entry.used_at = now
    entry.save(update_fields=["attempts", "last_attempt_at", "used_at"])
    return False

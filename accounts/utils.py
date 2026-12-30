import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from common.exceptions import ApiError

from .models import EmailOTP


def send_otp(user):
    """Create a new 6 digit OTP for the user and email it."""
    # secrets is safer than random for codes like this.
    # 06d keeps the zeros at the start, for example 004215
    code = f"{secrets.randbelow(1000000):06d}"
    now = timezone.now()

    EmailOTP.objects.update_or_create(
        user=user,
        defaults={
            "code_hash": make_password(code),
            "attempts": 0,
            "sent_at": now,
            "expires_at": now + timedelta(minutes=settings.OTP_EXPIRY_MINUTES),
        },
    )

    send_mail(
        subject="Verify your email",
        message=(
            f"Your OTP is {code}. "
            f"It is valid for {settings.OTP_EXPIRY_MINUTES} minutes."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
    )


def verify_otp(user, code):
    """Mark the user as verified if the OTP is correct, else raise an error."""
    with transaction.atomic():
        # Lock the row so that parallel requests cannot skip the attempt limit
        otp = EmailOTP.objects.select_for_update().filter(user=user).first()

        # Another request may have just used this OTP
        if otp is None:
            raise ApiError("Invalid email or OTP.", "invalid_otp")

        if otp.expires_at <= timezone.now():
            raise ApiError("OTP has expired. Please request a new one.", "otp_expired")

        if otp.attempts >= settings.OTP_MAX_ATTEMPTS:
            raise ApiError(
                "Too many wrong attempts. Please request a new OTP.",
                "otp_attempts_exceeded",
                429,
            )

        is_correct = check_password(code, otp.code_hash)
        if is_correct:
            user.profile.is_verified = True
            user.profile.save()
            # The OTP must not be used again
            otp.delete()
        else:
            otp.attempts += 1
            otp.save()

    # Raised outside the transaction, otherwise the attempt count is rolled back
    if not is_correct:
        raise ApiError("Invalid email or OTP.", "invalid_otp")

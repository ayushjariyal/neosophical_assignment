from django.contrib.auth.models import User
from django.db import models


class Profile(models.Model):
    """Extra user details, since the default User model must not be changed."""

    SEEKER = "seeker"
    FACILITATOR = "facilitator"
    ROLE_CHOICES = [
        (SEEKER, "Seeker"),
        (FACILITATOR, "Facilitator"),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    is_verified = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.user.email} ({self.role})"


class EmailOTP(models.Model):
    """Latest OTP of a user. A new OTP replaces the old one."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="email_otp")
    # Stored as a hash, same as a password
    code_hash = models.CharField(max_length=128)
    attempts = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField()
    expires_at = models.DateTimeField()

    def __str__(self):
        return f"OTP for {self.user.email}"

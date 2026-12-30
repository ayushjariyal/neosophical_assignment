from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Upper


class Event(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField()
    language = models.CharField(max_length=50)
    location = models.CharField(max_length=200)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    # Empty capacity means there is no limit
    capacity = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)]
    )
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name="events")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["starts_at"], name="event_starts_at_idx"),
            # The search ignores case and Django does that with UPPER() in SQL,
            # so the index must be on the upper case value to be useful
            models.Index(Upper("language"), name="event_language_idx"),
            models.Index(Upper("location"), name="event_location_idx"),
        ]

    def __str__(self):
        return self.title

    def enrolled_count(self):
        return self.enrollments.filter(status=Enrollment.ENROLLED).count()


class Enrollment(models.Model):
    ENROLLED = "enrolled"
    CANCELED = "canceled"
    STATUS_CHOICES = [
        (ENROLLED, "Enrolled"),
        (CANCELED, "Canceled"),
    ]

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="enrollments")
    seeker = models.ForeignKey(User, on_delete=models.CASCADE, related_name="enrollments")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=ENROLLED)

    # Used by the scheduled emails so that nobody gets the same email twice
    followup_sent_at = models.DateTimeField(null=True, blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            # Only active enrollments must be unique, so a seeker can
            # cancel and enroll again
            models.UniqueConstraint(
                fields=["event", "seeker"],
                condition=Q(status="enrolled"),
                name="unique_active_enrollment",
            )
        ]

    def __str__(self):
        return f"{self.seeker.email} - {self.event.title} ({self.status})"

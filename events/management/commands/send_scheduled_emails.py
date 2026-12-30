from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from events.models import Enrollment


class Command(BaseCommand):
    help = "Sends follow-up and reminder emails. Should run every minute."

    def handle(self, *args, **options):
        self.send_followups()
        self.send_reminders()

    def send_followups(self):
        """Email seekers who enrolled at least 1 hour ago."""
        one_hour_ago = timezone.now() - timedelta(hours=1)
        enrollments = Enrollment.objects.filter(
            status=Enrollment.ENROLLED,
            followup_sent_at__isnull=True,
            created_at__lte=one_hour_ago,
        ).select_related("event", "seeker")

        for enrollment in enrollments:
            event = enrollment.event
            is_sent = self.send_email(
                enrollment,
                subject=f"Thanks for enrolling in {event.title}",
                message=(
                    f"You are enrolled in {event.title}.\n"
                    f"Location: {event.location}\n"
                    f"Starts at: {event.starts_at:%d %b %Y, %H:%M} UTC"
                ),
            )
            if is_sent:
                enrollment.followup_sent_at = timezone.now()
                enrollment.save(update_fields=["followup_sent_at"])

    def send_reminders(self):
        """Email seekers whose event starts within the next hour."""
        now = timezone.now()
        enrollments = Enrollment.objects.filter(
            status=Enrollment.ENROLLED,
            reminder_sent_at__isnull=True,
            event__starts_at__gt=now,
            event__starts_at__lte=now + timedelta(hours=1),
        ).select_related("event", "seeker")

        for enrollment in enrollments:
            event = enrollment.event
            is_sent = self.send_email(
                enrollment,
                subject=f"Reminder: {event.title} starts soon",
                message=(
                    f"{event.title} starts at {event.starts_at:%H:%M} UTC.\n"
                    f"Location: {event.location}"
                ),
            )
            if is_sent:
                enrollment.reminder_sent_at = timezone.now()
                enrollment.save(update_fields=["reminder_sent_at"])

    def send_email(self, enrollment, subject, message):
        """Return True if the email was sent."""
        try:
            send_mail(
                subject=subject,
                message=message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[enrollment.seeker.email],
            )
        except Exception as error:
            # One failed email should not stop the others.
            # It is not marked as sent, so the next run tries again.
            self.stderr.write(f"Email failed for enrollment {enrollment.id}: {error}")
            return False
        return True

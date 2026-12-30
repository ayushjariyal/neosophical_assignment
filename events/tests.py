import threading
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from accounts.models import Profile

from .models import Enrollment, Event


def create_user(email, role):
    # No password, because these tests use force_authenticate instead of login
    user = User.objects.create_user(username=email, email=email)
    Profile.objects.create(user=user, role=role, is_verified=True)
    return user


def create_event(owner, starts_in_hours=24, **changes):
    """Create a 2 hour event. Use negative hours for an old event."""
    starts_at = timezone.now() + timedelta(hours=starts_in_hours)
    data = {
        "title": "Yoga class",
        "description": "Morning session",
        "language": "English",
        "location": "Delhi",
        "starts_at": starts_at,
        "ends_at": starts_at + timedelta(hours=2),
        "created_by": owner,
    }
    data.update(changes)
    return Event.objects.create(**data)


class BaseTestCase(APITestCase):
    def setUp(self):
        self.facilitator = create_user("facilitator@example.com", Profile.FACILITATOR)
        self.other_facilitator = create_user("other@example.com", Profile.FACILITATOR)
        self.seeker = create_user("seeker@example.com", Profile.SEEKER)
        self.other_seeker = create_user("seeker2@example.com", Profile.SEEKER)

    def login_as(self, user):
        self.client.force_authenticate(user)


class EventTests(BaseTestCase):
    def get_event_data(self, **changes):
        starts_at = timezone.now() + timedelta(days=1)
        data = {
            "title": "Meditation",
            "description": "For beginners",
            "language": "Hindi",
            "location": "Pune",
            "starts_at": starts_at.isoformat(),
            "ends_at": (starts_at + timedelta(hours=1)).isoformat(),
            "capacity": 10,
        }
        data.update(changes)
        return data

    def test_login_is_required(self):
        response = self.client.get("/events")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["code"], "not_authenticated")

    def test_facilitator_can_create_event(self):
        self.login_as(self.facilitator)
        response = self.client.post("/events", self.get_event_data())

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["created_by"], self.facilitator.id)

    def test_seeker_cannot_create_event(self):
        self.login_as(self.seeker)
        response = self.client.post("/events", self.get_event_data())

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "permission_denied")

    def test_event_dates_are_checked(self):
        self.login_as(self.facilitator)
        yesterday = (timezone.now() - timedelta(days=1)).isoformat()

        response = self.client.post("/events", self.get_event_data(starts_at=yesterday))
        self.assertEqual(response.status_code, 400)

        response = self.client.post("/events", self.get_event_data(ends_at=yesterday))
        self.assertEqual(response.status_code, 400)

    def test_only_creator_can_update_and_delete(self):
        event = create_event(self.facilitator)
        url = f"/events/{event.id}"

        for user in [self.other_facilitator, self.seeker]:
            self.login_as(user)
            self.assertEqual(self.client.get(url).status_code, 200)
            self.assertEqual(self.client.patch(url, {"title": "x"}).status_code, 403)
            self.assertEqual(self.client.delete(url).status_code, 403)

        self.login_as(self.facilitator)
        response = self.client.patch(url, {"title": "New title"})
        self.assertEqual(response.data["title"], "New title")
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_capacity_cannot_go_below_enrollments(self):
        event = create_event(self.facilitator, capacity=5)
        Enrollment.objects.create(event=event, seeker=self.seeker)
        Enrollment.objects.create(event=event, seeker=self.other_seeker)

        self.login_as(self.facilitator)
        response = self.client.patch(f"/events/{event.id}", {"capacity": 1})
        self.assertEqual(response.status_code, 400)
        response = self.client.patch(f"/events/{event.id}", {"capacity": 2})
        self.assertEqual(response.status_code, 200)

    def test_my_events_shows_counts(self):
        event = create_event(self.facilitator, capacity=5)
        create_event(self.other_facilitator)
        Enrollment.objects.create(event=event, seeker=self.seeker)
        Enrollment.objects.create(
            event=event, seeker=self.other_seeker, status=Enrollment.CANCELED
        )

        self.login_as(self.facilitator)
        response = self.client.get("/events/mine")
        self.assertEqual(response.data["count"], 1)
        # The canceled enrollment is not counted
        self.assertEqual(response.data["results"][0]["total_enrollments"], 1)
        self.assertEqual(response.data["results"][0]["available_seats"], 4)


class EventSearchTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.old = create_event(self.facilitator, -48, title="Old")
        self.later = create_event(
            self.facilitator, 72, title="Later", language="Hindi", location="Pune"
        )
        self.soon = create_event(
            self.facilitator, 24, title="Soon", description="Breathing basics"
        )
        self.login_as(self.seeker)

    def search(self, **params):
        """Return only the titles of the matching events."""
        response = self.client.get("/events", params)
        self.assertEqual(response.status_code, 200)
        return [event["title"] for event in response.data["results"]]

    def test_upcoming_events_come_first(self):
        self.assertEqual(self.search(), ["Soon", "Later", "Old"])

    def test_filters(self):
        tomorrow = (timezone.now() + timedelta(hours=36)).isoformat()

        self.assertEqual(self.search(location="pune"), ["Later"])
        self.assertEqual(self.search(language="hindi"), ["Later"])
        self.assertEqual(self.search(q="breathing"), ["Soon"])
        self.assertEqual(self.search(q="later"), ["Later"])
        self.assertEqual(self.search(starts_after=tomorrow), ["Later"])
        self.assertEqual(self.search(starts_before=tomorrow), ["Soon", "Old"])

    def test_wrong_date_gives_error(self):
        response = self.client.get("/events", {"starts_after": "tomorrow"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "validation_error")

    def test_pagination(self):
        response = self.client.get("/events", {"page_size": 2})
        self.assertEqual(
            list(response.data.keys()), ["count", "next", "previous", "results"]
        )
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 2)


class EnrollmentTests(BaseTestCase):
    def enroll(self, event):
        return self.client.post(f"/events/{event.id}/enroll")

    def test_seeker_can_enroll_only_once(self):
        event = create_event(self.facilitator)
        self.login_as(self.seeker)

        self.assertEqual(self.enroll(event).status_code, 201)
        response = self.enroll(event)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "already_enrolled")

    def test_facilitator_cannot_enroll(self):
        event = create_event(self.facilitator)
        self.login_as(self.other_facilitator)
        self.assertEqual(self.enroll(event).status_code, 403)

    def test_cannot_enroll_in_full_event(self):
        event = create_event(self.facilitator, capacity=1)
        self.login_as(self.seeker)
        self.enroll(event)

        self.login_as(self.other_seeker)
        self.assertEqual(self.enroll(event).data["code"], "event_full")

    def test_cannot_enroll_after_start(self):
        event = create_event(self.facilitator, -1)
        self.login_as(self.seeker)
        self.assertEqual(self.enroll(event).data["code"], "event_started")

    def test_cancel_frees_the_seat(self):
        event = create_event(self.facilitator, capacity=1)
        self.login_as(self.seeker)
        self.enroll(event)

        response = self.client.post(f"/events/{event.id}/cancel")
        self.assertEqual(response.data["status"], "canceled")
        response = self.client.post(f"/events/{event.id}/cancel")
        self.assertEqual(response.data["code"], "not_enrolled")

        # The same seeker can enroll again
        self.assertEqual(self.enroll(event).status_code, 201)

    def test_past_and_upcoming_lists(self):
        past = create_event(self.facilitator, -48)
        # Started one hour ago and still running
        running = create_event(self.facilitator, -1)
        future = create_event(self.facilitator, 24)
        for event in [past, running, future]:
            Enrollment.objects.create(event=event, seeker=self.seeker)
        # Enrollments of other seekers must not be visible
        Enrollment.objects.create(event=future, seeker=self.other_seeker)

        self.login_as(self.seeker)
        response = self.client.get("/enrollments/past")
        ids = [item["event"]["id"] for item in response.data["results"]]
        self.assertEqual(ids, [past.id])

        response = self.client.get("/enrollments/upcoming")
        ids = [item["event"]["id"] for item in response.data["results"]]
        self.assertEqual(ids, [running.id, future.id])


class LastSeatTests(APITransactionTestCase):
    """Needs real transactions, which APITestCase does not use."""

    def test_only_one_seeker_gets_the_last_seat(self):
        facilitator = create_user("facilitator@example.com", Profile.FACILITATOR)
        event = create_event(facilitator, capacity=1)
        status_codes = []

        def enroll(user):
            client = APIClient()
            client.force_authenticate(user)
            response = client.post(f"/events/{event.id}/enroll")
            status_codes.append(response.status_code)
            # Each thread opens its own database connection
            connection.close()

        threads = []
        for number in range(5):
            user = create_user(f"seeker{number}@example.com", Profile.SEEKER)
            threads.append(threading.Thread(target=enroll, args=[user]))
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(sorted(status_codes), [201, 409, 409, 409, 409])
        self.assertEqual(event.enrolled_count(), 1)


class ScheduledEmailTests(BaseTestCase):
    def enroll_old(self, event, status=Enrollment.ENROLLED):
        """Create an enrollment which is 61 minutes old."""
        enrollment = Enrollment.objects.create(
            event=event, seeker=self.seeker, status=status
        )
        # created_at is set automatically, so it can only be changed by update
        Enrollment.objects.filter(id=enrollment.id).update(
            created_at=timezone.now() - timedelta(minutes=61)
        )
        return enrollment

    def test_followup_is_sent_once(self):
        self.enroll_old(create_event(self.facilitator))
        call_command("send_scheduled_emails")
        call_command("send_scheduled_emails")

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Thanks for enrolling", mail.outbox[0].subject)

    def test_reminder_is_sent_once(self):
        event = create_event(self.facilitator, 0.5)
        Enrollment.objects.create(event=event, seeker=self.seeker)
        call_command("send_scheduled_emails")
        call_command("send_scheduled_emails")

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Reminder", mail.outbox[0].subject)

    def test_no_email_when_not_due_or_canceled(self):
        # Just enrolled and the event is tomorrow
        Enrollment.objects.create(
            event=create_event(self.facilitator), seeker=self.seeker
        )
        self.enroll_old(create_event(self.facilitator, 0.5), Enrollment.CANCELED)
        call_command("send_scheduled_emails")

        self.assertEqual(len(mail.outbox), 0)

    def test_moved_event_gets_a_new_reminder(self):
        event = create_event(self.facilitator, 0.5)
        enrollment = Enrollment.objects.create(
            event=event, seeker=self.seeker, reminder_sent_at=timezone.now()
        )
        new_start = timezone.now() + timedelta(hours=5)

        self.login_as(self.facilitator)
        response = self.client.patch(
            f"/events/{event.id}",
            {"starts_at": new_start, "ends_at": new_start + timedelta(hours=1)},
        )
        self.assertEqual(response.status_code, 200)
        enrollment.refresh_from_db()
        self.assertIsNone(enrollment.reminder_sent_at)

    def test_failed_email_is_tried_again(self):
        enrollment = self.enroll_old(create_event(self.facilitator))
        send_mail = "events.management.commands.send_scheduled_emails.send_mail"

        with patch(send_mail, side_effect=OSError("mail server is down")):
            # StringIO keeps the error message out of the test output
            call_command("send_scheduled_emails", stderr=StringIO())
        enrollment.refresh_from_db()
        self.assertIsNone(enrollment.followup_sent_at)

        call_command("send_scheduled_emails")
        self.assertEqual(len(mail.outbox), 1)

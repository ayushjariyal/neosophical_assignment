from django.db import transaction
from django.db.models import Case, Count, Q, Value, When
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsFacilitator, IsSeeker
from common.exceptions import ApiError

from .models import Enrollment, Event
from .permissions import IsEventOwner
from .serializers import (
    EnrollmentSerializer,
    EventFilterSerializer,
    EventSerializer,
    MyEventSerializer,
)


# Shows the search filters on the Swagger page
@extend_schema_view(get=extend_schema(parameters=[EventFilterSerializer]))
class EventListCreateView(generics.ListCreateAPIView):
    """GET searches events, POST creates an event."""

    serializer_class = EventSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsFacilitator()]
        return [IsAuthenticated()]

    def get_queryset(self):
        filter_serializer = EventFilterSerializer(data=self.request.query_params)
        filter_serializer.is_valid(raise_exception=True)
        filters = filter_serializer.validated_data

        events = Event.objects.all()

        if filters.get("location"):
            events = events.filter(location__iexact=filters["location"])
        if filters.get("language"):
            events = events.filter(language__iexact=filters["language"])
        if filters.get("starts_after"):
            events = events.filter(starts_at__gte=filters["starts_after"])
        if filters.get("starts_before"):
            events = events.filter(starts_at__lte=filters["starts_before"])
        if filters.get("q"):
            events = events.filter(
                Q(title__icontains=filters["q"])
                | Q(description__icontains=filters["q"])
            )

        # id is added so that events with the same time keep a fixed order,
        # otherwise an event can repeat on the next page
        if filters.get("ordering"):
            return events.order_by(filters["ordering"], "id")

        # Default order: upcoming events first, then the ones already started
        has_started = Case(
            When(starts_at__lte=timezone.now(), then=Value(1)),
            default=Value(0),
        )
        return events.annotate(has_started=has_started).order_by(
            "has_started", "starts_at", "id"
        )

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class EventDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Any logged in user can view an event, only its creator can change it."""

    serializer_class = EventSerializer

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated()]
        return [IsAuthenticated(), IsFacilitator(), IsEventOwner()]

    def get_queryset(self):
        # Lock the event while updating, so that nobody can enroll
        # between the capacity check and the save
        if self.request.method in ["PUT", "PATCH"]:
            return Event.objects.select_for_update()
        return Event.objects.all()

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        old_starts_at = serializer.instance.starts_at
        event = serializer.save()

        # The event was moved, so seekers need a reminder for the new time
        if event.starts_at != old_starts_at:
            event.enrollments.update(reminder_sent_at=None)


class MyEventsView(generics.ListAPIView):
    """Events of the logged in facilitator with enrollment counts."""

    serializer_class = MyEventSerializer
    permission_classes = [IsAuthenticated, IsFacilitator]

    def get_queryset(self):
        # Counting in the query avoids one extra query for each event
        active_enrollments = Count(
            "enrollments", filter=Q(enrollments__status=Enrollment.ENROLLED)
        )
        return (
            Event.objects.filter(created_by=self.request.user)
            .annotate(total_enrollments=active_enrollments)
            .order_by("-starts_at", "id")
        )


class EnrollView(APIView):
    permission_classes = [IsAuthenticated, IsSeeker]

    @extend_schema(request=None, responses={201: EnrollmentSerializer})
    @transaction.atomic
    def post(self, request, pk):
        # Lock the event row. If two seekers want the last seat, the second
        # one waits here until the first one is saved.
        event = get_object_or_404(Event.objects.select_for_update(), pk=pk)

        if event.starts_at <= timezone.now():
            raise ApiError("This event has already started.", "event_started")

        already_enrolled = Enrollment.objects.filter(
            event=event, seeker=request.user, status=Enrollment.ENROLLED
        ).exists()
        if already_enrolled:
            raise ApiError(
                "You are already enrolled in this event.", "already_enrolled", 409
            )

        if event.capacity is not None and event.enrolled_count() >= event.capacity:
            raise ApiError("This event is full.", "event_full", 409)

        enrollment = Enrollment.objects.create(event=event, seeker=request.user)
        return Response(
            EnrollmentSerializer(enrollment).data, status=status.HTTP_201_CREATED
        )


class CancelEnrollmentView(APIView):
    permission_classes = [IsAuthenticated, IsSeeker]

    @extend_schema(request=None, responses={200: EnrollmentSerializer})
    def post(self, request, pk):
        event = get_object_or_404(Event, pk=pk)
        enrollment = Enrollment.objects.filter(
            event=event, seeker=request.user, status=Enrollment.ENROLLED
        ).first()

        if enrollment is None:
            raise ApiError("You are not enrolled in this event.", "not_enrolled", 404)

        if event.starts_at <= timezone.now():
            raise ApiError("This event has already started.", "event_started")

        enrollment.status = Enrollment.CANCELED
        enrollment.save()
        return Response(EnrollmentSerializer(enrollment).data)


class PastEnrollmentsView(generics.ListAPIView):
    """Enrollments of the seeker for events which have ended."""

    serializer_class = EnrollmentSerializer
    permission_classes = [IsAuthenticated, IsSeeker]

    def get_queryset(self):
        return (
            Enrollment.objects.filter(
                seeker=self.request.user,
                status=Enrollment.ENROLLED,
                event__ends_at__lte=timezone.now(),
            )
            .select_related("event")
            .order_by("-event__starts_at", "id")
        )


class UpcomingEnrollmentsView(generics.ListAPIView):
    """Enrollments of the seeker for events which have not ended yet."""

    serializer_class = EnrollmentSerializer
    permission_classes = [IsAuthenticated, IsSeeker]

    def get_queryset(self):
        return (
            Enrollment.objects.filter(
                seeker=self.request.user,
                status=Enrollment.ENROLLED,
                event__ends_at__gt=timezone.now(),
            )
            .select_related("event")
            .order_by("event__starts_at", "id")
        )

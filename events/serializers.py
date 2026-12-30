from django.utils import timezone
from rest_framework import serializers

from .models import Enrollment, Event


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = [
            "id",
            "title",
            "description",
            "language",
            "location",
            "starts_at",
            "ends_at",
            "capacity",
            "created_by",
            "created_at",
            "updated_at",
        ]
        # created_by is always the logged in user, see the create view
        read_only_fields = ["created_by"]

    def validate_starts_at(self, value):
        # An event which already started can still be edited,
        # as long as its start time is not changed
        if self.instance and self.instance.starts_at == value:
            return value

        if value <= timezone.now():
            raise serializers.ValidationError("Start time must be in the future.")
        return value

    def validate_capacity(self, value):
        # Do not allow fewer seats than the seekers already enrolled
        if self.instance and value is not None:
            if value < self.instance.enrolled_count():
                raise serializers.ValidationError(
                    "Capacity cannot be less than the current enrollments."
                )
        return value

    def validate(self, data):
        # In a PATCH request only one of the dates may be sent,
        # so take the other one from the saved event
        starts_at = data.get("starts_at")
        ends_at = data.get("ends_at")
        if self.instance:
            starts_at = starts_at or self.instance.starts_at
            ends_at = ends_at or self.instance.ends_at

        if ends_at <= starts_at:
            raise serializers.ValidationError(
                {"ends_at": "End time must be after the start time."}
            )
        return data


class MyEventSerializer(serializers.ModelSerializer):
    """Event with its enrollment numbers, shown only to its creator."""

    # This value is added by the query in MyEventsView
    total_enrollments = serializers.IntegerField()
    available_seats = serializers.SerializerMethodField()

    class Meta:
        model = Event
        fields = EventSerializer.Meta.fields + ["total_enrollments", "available_seats"]

    def get_available_seats(self, event) -> int | None:
        # null means unlimited seats
        if event.capacity is None:
            return None
        return event.capacity - event.total_enrollments


class EventFilterSerializer(serializers.Serializer):
    """Checks the query params of the event search."""

    location = serializers.CharField(required=False, allow_blank=True)
    language = serializers.CharField(required=False, allow_blank=True)
    starts_after = serializers.DateTimeField(required=False)
    starts_before = serializers.DateTimeField(required=False)
    q = serializers.CharField(required=False, allow_blank=True)
    ordering = serializers.ChoiceField(
        choices=["starts_at", "-starts_at"], required=False
    )


class EnrollmentSerializer(serializers.ModelSerializer):
    event = EventSerializer()

    class Meta:
        model = Enrollment
        fields = ["id", "event", "status", "created_at", "updated_at"]

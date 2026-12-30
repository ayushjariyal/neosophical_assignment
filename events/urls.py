from django.urls import path

from .views import (
    CancelEnrollmentView,
    EnrollView,
    EventDetailView,
    EventListCreateView,
    MyEventsView,
    PastEnrollmentsView,
    UpcomingEnrollmentsView,
)


urlpatterns = [
    path("events", EventListCreateView.as_view()),
    path("events/mine", MyEventsView.as_view()),
    path("events/<int:pk>", EventDetailView.as_view()),
    path("events/<int:pk>/enroll", EnrollView.as_view()),
    path("events/<int:pk>/cancel", CancelEnrollmentView.as_view()),
    path("enrollments/past", PastEnrollmentsView.as_view()),
    path("enrollments/upcoming", UpcomingEnrollmentsView.as_view()),
]

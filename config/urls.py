from django.urls import include, path


urlpatterns = [
    path("auth/", include("accounts.urls")),
    path("", include("events.urls")),
]

# Used when DEBUG is False, so unknown urls and crashes also return JSON
handler404 = "common.exceptions.not_found"
handler500 = "common.exceptions.server_error"

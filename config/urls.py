from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


urlpatterns = [
    path("auth/", include("accounts.urls")),
    path("", include("events.urls")),
    # API docs, open to everyone
    path("schema", SpectacularAPIView.as_view(), name="schema"),
    path("docs", SpectacularSwaggerView.as_view(url_name="schema")),
]

# Used when DEBUG is False, so unknown urls and crashes also return JSON
handler404 = "common.exceptions.not_found"
handler500 = "common.exceptions.server_error"

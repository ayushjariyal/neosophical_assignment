from rest_framework.permissions import BasePermission

from .models import Profile


def has_role(user, role):
    # Users made from the command line have no profile
    if not hasattr(user, "profile"):
        return False
    return user.profile.role == role


class IsSeeker(BasePermission):
    message = "Only seekers can do this."

    def has_permission(self, request, view):
        return has_role(request.user, Profile.SEEKER)


class IsFacilitator(BasePermission):
    message = "Only facilitators can do this."

    def has_permission(self, request, view):
        return has_role(request.user, Profile.FACILITATOR)

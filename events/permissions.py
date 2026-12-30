from rest_framework.permissions import BasePermission


class IsEventOwner(BasePermission):
    message = "Only the creator of this event can do this."

    def has_object_permission(self, request, view, obj):
        return obj.created_by_id == request.user.id

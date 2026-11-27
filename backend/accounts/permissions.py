from rest_framework.permissions import BasePermission, SAFE_METHODS

from .models import User


class IsAuthorizedStaff(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.is_staff
            and user.role in User.Role.values
        )


class IsSuperAdmin(IsAuthorizedStaff):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.user.role == User.Role.SUPER_ADMIN
        )


class IsSuperAdminOrReadOnly(IsAuthorizedStaff):
    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return (
            request.method in SAFE_METHODS
            or request.user.role == User.Role.SUPER_ADMIN
        )

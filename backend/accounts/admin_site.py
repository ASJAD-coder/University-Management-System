from django.contrib.admin import AdminSite

from .models import User


class RoleBasedAdminSite(AdminSite):
    def has_permission(self, request):
        user = request.user
        return bool(
            user.is_active
            and user.is_staff
            and user.role == User.Role.SUPER_ADMIN
        )

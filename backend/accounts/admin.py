from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.utils.translation import gettext_lazy as _

from .models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        (_("Personal info"), {"fields": ("first_name", "last_name", "email")}),
        (_("Access"), {"fields": ("role", "is_active", "google_login_enabled")}),
        (_("Important dates"), {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("username", "password1", "password2", "role"),
            },
        ),
    )
    list_display = (
        "username",
        "email",
        "first_name",
        "last_name",
        "role",
        "is_active",
        "google_login_enabled",
    )
    list_filter = ("role", "is_active", "google_login_enabled")
    search_fields = ("username", "first_name", "last_name", "email")
    ordering = ("username",)

    @staticmethod
    def _is_super_admin(request):
        user = request.user
        return bool(
            user.is_active
            and user.is_staff
            and user.role == User.Role.SUPER_ADMIN
        )

    def has_module_permission(self, request):
        return self._is_super_admin(request)

    def has_view_permission(self, request, obj=None):
        return self._is_super_admin(request)

    def has_add_permission(self, request):
        return self._is_super_admin(request)

    def has_change_permission(self, request, obj=None):
        return self._is_super_admin(request)

    def has_delete_permission(self, request, obj=None):
        return self._is_super_admin(request)

    def save_model(self, request, obj, form, change):
        obj.is_staff = True
        super().save_model(request, obj, form, change)

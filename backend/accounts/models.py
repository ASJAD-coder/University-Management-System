from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import UserManager as DjangoUserManager
from django.db import models


class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", self.model.Role.SUPER_ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        SUPER_ADMIN = "SUPER_ADMIN", "Super Admin"
        ACCOUNTANT = "ACCOUNTANT", "Accountant"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.ACCOUNTANT,
    )
    google_login_enabled = models.BooleanField(default=False)
    objects = UserManager()

    def __str__(self):
        return self.username

    def has_perm(self, perm, obj=None):
        if (
            self.is_active
            and self.is_staff
            and self.role == self.Role.SUPER_ADMIN
        ):
            return True
        return super().has_perm(perm, obj)

    def has_module_perms(self, app_label):
        if (
            self.is_active
            and self.is_staff
            and self.role == self.Role.SUPER_ADMIN
        ):
            return True
        return super().has_module_perms(app_label)


class LoginLockout(models.Model):
    """Consecutive failed sign-ins per (lower-cased) username."""

    username = models.CharField(max_length=150, unique=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    first_failed_at = models.DateTimeField(blank=True, null=True)
    locked_until = models.DateTimeField(blank=True, null=True)

    def __str__(self):
        return f"{self.username} ({self.failed_attempts} failed)"

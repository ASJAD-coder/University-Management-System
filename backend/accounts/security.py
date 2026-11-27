import math
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from .models import LoginLockout


@dataclass(frozen=True)
class FailureResult:
    attempts_remaining: int
    locked_seconds: int
    locked_now: bool


def lockout_key(username):
    return str(username or "").strip().lower()[:150]


def lockout_seconds_remaining(username):
    key = lockout_key(username)
    if not key:
        return 0
    locked_until = (
        LoginLockout.objects.filter(username=key)
        .values_list("locked_until", flat=True)
        .first()
    )
    now = timezone.now()
    if locked_until is None or locked_until <= now:
        return 0
    return math.ceil((locked_until - now).total_seconds())


def attempts_remaining(username):
    key = lockout_key(username)
    record = LoginLockout.objects.filter(username=key).first()
    if record is None or _window_expired(record, timezone.now()):
        return settings.LOGIN_MAX_FAILED_ATTEMPTS
    return max(settings.LOGIN_MAX_FAILED_ATTEMPTS - record.failed_attempts, 0)


def _window_expired(record, now):
    window = timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
    if record.locked_until is not None:
        return record.locked_until <= now
    return record.first_failed_at is None or now - record.first_failed_at > window


@transaction.atomic
def register_failed_login(username):
    key = lockout_key(username)
    if not key:
        return FailureResult(settings.LOGIN_MAX_FAILED_ATTEMPTS, 0, False)

    now = timezone.now()
    record, _ = LoginLockout.objects.select_for_update().get_or_create(username=key)
    if record.locked_until is not None and record.locked_until > now:
        remaining = math.ceil((record.locked_until - now).total_seconds())
        return FailureResult(0, remaining, False)

    if _window_expired(record, now):
        record.failed_attempts = 0
        record.first_failed_at = now
        record.locked_until = None

    record.failed_attempts += 1
    locked_now = record.failed_attempts >= settings.LOGIN_MAX_FAILED_ATTEMPTS
    if locked_now:
        record.locked_until = now + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
    record.save()

    return FailureResult(
        attempts_remaining=max(settings.LOGIN_MAX_FAILED_ATTEMPTS - record.failed_attempts, 0),
        locked_seconds=settings.LOGIN_LOCKOUT_MINUTES * 60 if locked_now else 0,
        locked_now=locked_now,
    )


def clear_failed_logins(username):
    LoginLockout.objects.filter(username=lockout_key(username)).delete()


def lockout_message(seconds):
    minutes = max(math.ceil(seconds / 60), 1)
    unit = "minute" if minutes == 1 else "minutes"
    return (
        "Too many failed sign-in attempts. For your security this account is "
        f"temporarily locked. Try again in {minutes} {unit}."
    )


class LockoutAwareModelBackend(ModelBackend):
    """ModelBackend that refuses every password check while a username is locked.

    Every password check in the system (API sign-in, Django admin, allauth
    pages, password re-confirmation) goes through django.contrib.auth.authenticate,
    so the lock applies everywhere. Raising PermissionDenied stops Django from
    trying the remaining backends.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(get_user_model().USERNAME_FIELD)
        if username and lockout_seconds_remaining(username):
            raise PermissionDenied("Account temporarily locked.")
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is not None:
            clear_failed_logins(username)
        return user

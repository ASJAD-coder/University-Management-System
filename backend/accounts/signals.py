from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from audit.models import AuditLog
from audit.services import record_event

from .security import register_failed_login


@receiver(user_login_failed, dispatch_uid="accounts.failed_login")
def handle_failed_login(sender, credentials, request=None, **kwargs):
    username = str(credentials.get("username") or "")
    result = register_failed_login(username)
    record_event(
        AuditLog.Action.LOGIN_FAILED,
        request=request,
        username=username,
        summary="Wrong username or password.",
    )
    if result.locked_now:
        record_event(
            AuditLog.Action.ACCOUNT_LOCKED,
            request=request,
            username=username,
            summary="Locked after too many failed sign-in attempts.",
        )


@receiver(user_logged_in, dispatch_uid="accounts.logged_in")
def handle_logged_in(sender, request, user, **kwargs):
    record_event(AuditLog.Action.LOGIN, request=request, actor=user, summary="Signed in.")


@receiver(user_logged_out, dispatch_uid="accounts.logged_out")
def handle_logged_out(sender, request, user, **kwargs):
    if user is not None:
        record_event(AuditLog.Action.LOGOUT, request=request, actor=user, summary="Signed out.")

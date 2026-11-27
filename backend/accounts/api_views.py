import secrets
import time

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.http import HttpResponseRedirect
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from allauth.socialaccount.adapter import get_adapter
from allauth.socialaccount.providers.base.constants import AuthProcess
from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from audit.mixins import AuditedViewSetMixin
from audit.models import AuditLog
from audit.services import record_event

from .models import User
from .permissions import IsAuthorizedStaff, IsSuperAdmin
from .google_linking import (
    GOOGLE_LINK_AUTHORIZATION_TTL,
    GOOGLE_LINK_SESSION_KEY,
    GOOGLE_LINK_STATE_PURPOSE,
)
from .security import (
    attempts_remaining,
    clear_failed_logins,
    lockout_message,
    lockout_seconds_remaining,
)
from .serializers import (
    ChangePasswordSerializer,
    CurrentUserSerializer,
    GoogleLinkInitiationSerializer,
    LoginSerializer,
    StaffUserSerializer,
)


def locked_response(seconds):
    return Response(
        {"detail": lockout_message(seconds), "retry_after_seconds": seconds},
        status=status.HTTP_429_TOO_MANY_REQUESTS,
        headers={"Retry-After": str(seconds)},
    )


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data["username"]

        locked_for = lockout_seconds_remaining(username)
        if locked_for:
            return locked_response(locked_for)

        user = authenticate(
            request,
            username=username,
            password=serializer.validated_data["password"],
        )
        if user is None or not user.is_active:
            locked_for = lockout_seconds_remaining(username)
            if locked_for:
                return locked_response(locked_for)
            return Response(
                {
                    "detail": "Invalid username or password.",
                    "attempts_remaining": attempts_remaining(username),
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if not user.is_staff or user.role not in User.Role.values:
            return Response(
                {"detail": "This account is not authorized to access the system."},
                status=status.HTTP_403_FORBIDDEN,
            )

        login(request, user)
        return Response(CurrentUserSerializer(user).data)


@method_decorator(csrf_protect, name="dispatch")
class LogoutView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    def post(self, request):
        logout(request)
        return Response({"detail": "Logged out."})


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CurrentUserView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthorizedStaff]

    def get(self, request):
        return Response(CurrentUserSerializer(request.user).data)


@method_decorator(csrf_protect, name="dispatch")
class ChangePasswordView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthorizedStaff]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = request.user

        locked_for = lockout_seconds_remaining(user.get_username())
        if locked_for:
            return locked_response(locked_for)
        verified = authenticate(
            request,
            username=user.get_username(),
            password=serializer.validated_data["current_password"],
        )
        if verified is None or verified.pk != user.pk:
            locked_for = lockout_seconds_remaining(user.get_username())
            if locked_for:
                logout(request)
                return locked_response(locked_for)
            raise ValidationError({"current_password": "Your current password is incorrect."})

        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        update_session_auth_hash(request, user)
        record_event(
            AuditLog.Action.PASSWORD_CHANGED,
            request=request,
            obj=user,
            summary="Changed own password.",
        )
        return Response({"detail": "Your password has been changed."})


@method_decorator(csrf_protect, name="dispatch")
class GoogleLinkInitiationView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthorizedStaff]

    def post(self, request):
        serializer = GoogleLinkInitiationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        authenticated_user = authenticate(
            request,
            username=user.get_username(),
            password=serializer.validated_data["password"],
        )
        if (
            authenticated_user is None
            or authenticated_user.pk != user.pk
            or not authenticated_user.is_active
            or not authenticated_user.is_staff
            or authenticated_user.role not in User.Role.values
        ):
            return Response(
                {"detail": "Password reauthentication failed."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        nonce = secrets.token_urlsafe(32)
        expires_at = int(time.time()) + GOOGLE_LINK_AUTHORIZATION_TTL
        request.session[GOOGLE_LINK_SESSION_KEY] = {
            "user_id": user.pk,
            "nonce": nonce,
            "expires_at": expires_at,
        }
        provider = get_adapter().get_provider(request, provider="google")
        redirect_response = provider.redirect(
            request,
            process=AuthProcess.CONNECT,
            data={
                "purpose": GOOGLE_LINK_STATE_PURPOSE,
                "user_id": user.pk,
                "nonce": nonce,
                "expires_at": expires_at,
            },
        )
        if not isinstance(redirect_response, HttpResponseRedirect):
            return redirect_response
        return Response({"authorization_url": redirect_response["Location"]})


class StaffUserViewSet(AuditedViewSetMixin, viewsets.ModelViewSet):
    queryset = User.objects.filter(is_staff=True).order_by("username")
    serializer_class = StaffUserSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsSuperAdmin]

    @staticmethod
    def _other_active_super_admins(user):
        return (
            User.objects.filter(is_staff=True, is_active=True, role=User.Role.SUPER_ADMIN)
            .exclude(pk=user.pk)
            .exists()
        )

    def perform_update(self, serializer):
        instance = serializer.instance
        data = serializer.validated_data
        new_role = data.get("role", instance.role)
        new_active = data.get("is_active", instance.is_active)

        if instance.pk == self.request.user.pk:
            if new_role != instance.role:
                raise ValidationError({"role": "You cannot change your own role."})
            if not new_active:
                raise ValidationError({"is_active": "You cannot deactivate your own account."})

        loses_super_admin = (
            instance.role == User.Role.SUPER_ADMIN
            and instance.is_active
            and (new_role != User.Role.SUPER_ADMIN or not new_active)
        )
        if loses_super_admin and not self._other_active_super_admins(instance):
            raise ValidationError(
                {"detail": "At least one active super admin must remain in the system."}
            )
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        if instance.pk == self.request.user.pk:
            raise ValidationError({"detail": "You cannot delete your own account."})
        if (
            instance.role == User.Role.SUPER_ADMIN
            and instance.is_active
            and not self._other_active_super_admins(instance)
        ):
            raise ValidationError(
                {"detail": "At least one active super admin must remain in the system."}
            )
        super().perform_destroy(instance)

    @action(detail=True, methods=["post"])
    def unlock(self, request, *args, **kwargs):
        user = self.get_object()
        clear_failed_logins(user.username)
        record_event(
            AuditLog.Action.ACCOUNT_UNLOCKED,
            request=request,
            obj=user,
            summary=f"Unlocked sign-in for {user.username}.",
        )
        return Response(self.get_serializer(user).data)

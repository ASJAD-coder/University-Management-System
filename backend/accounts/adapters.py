import secrets
import time

from django.http import HttpRequest, HttpResponseForbidden

from allauth.account.adapter import DefaultAccountAdapter
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialAccount, SocialLogin
from allauth.socialaccount.providers.base.constants import AuthProcess

from .models import User
from .google_linking import (
    GOOGLE_LINK_AUTHORIZATION_TTL,
    GOOGLE_LINK_SESSION_KEY,
    GOOGLE_LINK_STATE_PURPOSE,
)


class RestrictedAccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request: HttpRequest) -> bool:
        return False


class RestrictedGoogleSocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_auto_signup_allowed(
        self, request: HttpRequest, sociallogin: SocialLogin
    ) -> bool:
        return False

    def is_open_for_signup(
        self, request: HttpRequest, sociallogin: SocialLogin
    ) -> bool:
        return False

    def pre_social_login(
        self, request: HttpRequest, sociallogin: SocialLogin
    ) -> None:
        if sociallogin.state.get("process") == AuthProcess.CONNECT:
            self._validate_explicit_link(request, sociallogin)
            return

        account = sociallogin.account
        user = sociallogin.user
        eligible = (
            account.provider == "google"
            and sociallogin.is_existing
            and user is not None
            and user.is_active
            and user.is_staff
            and user.role in User.Role.values
            and (
                not request.user.is_authenticated
                or request.user.pk == user.pk
            )
            and user.google_login_enabled
            and account.extra_data.get("email_verified") is True
            and SocialAccount.objects.filter(
                pk=account.pk,
                provider="google",
                uid=account.uid,
                user_id=user.pk,
            ).exists()
        )
        if not eligible:
            raise ImmediateHttpResponse(
                HttpResponseForbidden("Google sign-in is not permitted.")
            )

    def _validate_explicit_link(
        self, request: HttpRequest, sociallogin: SocialLogin
    ) -> None:
        authorization = request.session.pop(GOOGLE_LINK_SESSION_KEY, None)
        state_data = sociallogin.state.get("data")
        user = request.user
        account = sociallogin.account
        now = int(time.time())
        authorization_expiry = (
            authorization.get("expires_at")
            if isinstance(authorization, dict)
            else None
        )
        state_expiry = (
            state_data.get("expires_at") if isinstance(state_data, dict) else None
        )
        valid_state = (
            isinstance(state_data, dict)
            and state_data.get("purpose") == GOOGLE_LINK_STATE_PURPOSE
            and isinstance(authorization, dict)
            and isinstance(authorization_expiry, int)
            and now <= authorization_expiry <= now + GOOGLE_LINK_AUTHORIZATION_TTL
            and authorization.get("user_id") == getattr(user, "pk", None)
            and state_data.get("user_id") == authorization.get("user_id")
            and state_expiry == authorization_expiry
            and isinstance(authorization.get("nonce"), str)
            and isinstance(state_data.get("nonce"), str)
            and secrets.compare_digest(
                authorization["nonce"],
                state_data["nonce"],
            )
        )
        eligible_user = (
            user
            and user.is_authenticated
            and user.is_active
            and user.is_staff
            and user.role in User.Role.values
        )
        eligible_identity = (
            account.provider == "google"
            and isinstance(account.uid, str)
            and bool(account.uid)
            and account.extra_data.get("sub") == account.uid
            and not sociallogin.is_existing
            and not SocialAccount.objects.filter(
                provider="google",
                uid=account.uid,
            ).exists()
        )
        if not valid_state or not eligible_user or not eligible_identity:
            raise ImmediateHttpResponse(
                HttpResponseForbidden("Google account linking is not permitted.")
            )

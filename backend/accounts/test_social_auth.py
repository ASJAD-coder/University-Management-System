from types import SimpleNamespace
from unittest.mock import patch

from allauth.core.exceptions import ImmediateHttpResponse
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponseForbidden
from django.test import SimpleTestCase

from accounts.adapters import (
    RestrictedAccountAdapter,
    RestrictedGoogleSocialAccountAdapter,
)
from accounts.models import User


class RestrictedAccountAdapterTests(SimpleTestCase):
    def setUp(self):
        self.adapter = RestrictedAccountAdapter()

    def test_local_signup_is_disabled(self):
        self.assertFalse(self.adapter.is_open_for_signup(None))


class RestrictedGoogleSocialAccountAdapterTests(SimpleTestCase):
    def setUp(self):
        self.adapter = RestrictedGoogleSocialAccountAdapter()
        self.user = SimpleNamespace(
            pk=17,
            is_active=True,
            is_staff=True,
            role=User.Role.ACCOUNTANT,
            google_login_enabled=True,
        )
        self.account = SimpleNamespace(
            pk=23,
            uid="google-subject-123",
            provider="google",
            extra_data={"email_verified": True},
        )
        self.sociallogin = SimpleNamespace(
            account=self.account,
            user=self.user,
            is_existing=True,
            state={},
        )
        self.request = SimpleNamespace(user=AnonymousUser())

    def allow_linked_identity(self):
        return patch(
            "accounts.adapters.SocialAccount.objects.filter",
            return_value=SimpleNamespace(exists=lambda: True),
        )

    def test_auto_signup_and_signup_are_disabled(self):
        self.assertFalse(
            self.adapter.is_auto_signup_allowed(self.request, self.sociallogin)
        )
        self.assertFalse(
            self.adapter.is_open_for_signup(self.request, self.sociallogin)
        )

    def test_allows_existing_approved_active_staff_identity(self):
        with self.allow_linked_identity():
            self.assertIsNone(
                self.adapter.pre_social_login(self.request, self.sociallogin)
            )

    def test_rejects_unlinked_identity_even_when_email_matches(self):
        self.sociallogin.is_existing = False
        with self.assertRaises(ImmediateHttpResponse) as error:
            self.adapter.pre_social_login(self.request, self.sociallogin)

        self.assertIsInstance(error.exception.response, HttpResponseForbidden)

    def test_rejects_inactive_nonstaff_unknown_role_or_unapproved_user(self):
        for field, value in (
            ("is_active", False),
            ("is_staff", False),
            ("role", "STUDENT"),
            ("google_login_enabled", False),
        ):
            with self.subTest(field=field):
                setattr(self.user, field, value)
                with self.allow_linked_identity(), self.assertRaises(
                    ImmediateHttpResponse
                ):
                    self.adapter.pre_social_login(self.request, self.sociallogin)
                setattr(
                    self.user,
                    field,
                    {
                        "is_active": True,
                        "is_staff": True,
                        "role": User.Role.ACCOUNTANT,
                        "google_login_enabled": True,
                    }[field],
                )

    def test_rejects_unverified_google_email(self):
        self.account.extra_data["email_verified"] = False
        with self.allow_linked_identity(), self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(self.request, self.sociallogin)

    def test_rejects_existing_identity_linked_to_another_account(self):
        with patch(
            "accounts.adapters.SocialAccount.objects.filter",
            return_value=SimpleNamespace(exists=lambda: False),
        ), self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(self.request, self.sociallogin)

    def test_does_not_switch_an_authenticated_session_to_another_user(self):
        self.request.user = SimpleNamespace(is_authenticated=True, pk=99)
        with self.allow_linked_identity(), self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(self.request, self.sociallogin)

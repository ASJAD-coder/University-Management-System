import time
from types import SimpleNamespace
from unittest.mock import patch

from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.internal.flows.connect import do_connect
from allauth.socialaccount.models import SocialAccount, SocialLogin
from django.contrib.auth import get_user_model
from django.http import HttpResponseRedirect
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils.crypto import constant_time_compare
from rest_framework.test import APIClient

from .adapters import RestrictedGoogleSocialAccountAdapter
from .google_linking import (
    GOOGLE_LINK_AUTHORIZATION_TTL,
    GOOGLE_LINK_SESSION_KEY,
    GOOGLE_LINK_STATE_PURPOSE,
)
from .models import User
from .views import google_link_cancelled


class GoogleLinkInitiationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="link-staff",
            password="Correct-password-123!",
            is_staff=True,
            role=User.Role.ACCOUNTANT,
            google_login_enabled=False,
        )
        self.client = APIClient()
        self.client.force_login(self.user)

    def test_initiation_reauthenticates_and_stashes_short_lived_state(self):
        redirect_response = HttpResponseRedirect("https://accounts.google.test/oauth")
        with patch("accounts.api_views.get_adapter") as get_adapter:
            get_adapter.return_value.get_provider.return_value.redirect.return_value = (
                redirect_response
            )
            response = self.client.post(
                reverse("auth-google-link"),
                {"password": "Correct-password-123!"},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["authorization_url"],
            "https://accounts.google.test/oauth",
        )
        session = self.client.session
        authorization = session[GOOGLE_LINK_SESSION_KEY]
        self.assertEqual(authorization["user_id"], self.user.pk)
        self.assertGreater(authorization["expires_at"], int(time.time()))
        self.assertLessEqual(
            authorization["expires_at"] - int(time.time()),
            GOOGLE_LINK_AUTHORIZATION_TTL,
        )
        self.assertTrue(
            constant_time_compare(
                authorization["nonce"],
                get_adapter.return_value.get_provider.return_value.redirect.call_args.kwargs[
                    "data"
                ]["nonce"],
            )
        )
        self.user.refresh_from_db()
        self.assertFalse(self.user.google_login_enabled)

    def test_anonymous_user_is_rejected(self):
        self.client.logout()
        response = self.client.post(
            reverse("auth-google-link"),
            {"password": "Correct-password-123!"},
            format="json",
        )
        self.assertIn(response.status_code, (401, 403))

    def test_inactive_staff_is_rejected(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("auth-google-link"),
            {"password": "Correct-password-123!"},
            format="json",
        )
        self.assertIn(response.status_code, (401, 403))

    def test_unauthorized_role_is_rejected(self):
        self.user.role = "UNAUTHORIZED"
        self.user.save(update_fields=["role"])
        response = self.client.post(
            reverse("auth-google-link"),
            {"password": "Correct-password-123!"},
            format="json",
        )
        self.assertIn(response.status_code, (401, 403))

    def test_incorrect_password_is_rejected(self):
        response = self.client.post(
            reverse("auth-google-link"),
            {"password": "incorrect"},
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_csrf_is_required(self):
        csrf_client = APIClient(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        response = csrf_client.post(
            reverse("auth-google-link"),
            {"password": "Correct-password-123!"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)


class GoogleLinkCallbackTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="link-target",
            password="Unchanged-password-123!",
            email="staff@example.edu",
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
            google_login_enabled=False,
        )
        self.other_user = User.objects.create_user(
            username="other-staff",
            password="Other-password-123!",
            email="other@example.edu",
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        self.adapter = RestrictedGoogleSocialAccountAdapter()
        self.factory = RequestFactory()

    def make_request_and_sociallogin(
        self,
        *,
        uid="google-sub-123",
        extra_data=None,
        state_data=None,
        authorization=None,
        social_user=None,
    ):
        request = self.factory.get("/accounts/google/login/callback/")
        request.user = self.user
        request.session = {}
        data = {
            "purpose": GOOGLE_LINK_STATE_PURPOSE,
            "user_id": self.user.pk,
            "nonce": "single-use-nonce",
            "expires_at": int(time.time()) + 120,
        }
        if state_data is not None:
            data = state_data
        if authorization is None:
            authorization = {
                "user_id": self.user.pk,
                "nonce": data.get("nonce", "single-use-nonce"),
                "expires_at": data.get("expires_at", int(time.time()) + 120),
            }
        request.session[GOOGLE_LINK_SESSION_KEY] = authorization
        account = SocialAccount(
            provider="google",
            uid=uid,
            extra_data=extra_data or {"sub": uid, "email": "staff@example.edu"},
        )
        sociallogin = SocialLogin(
            account=account,
            user=social_user or User(username="unsaved-google-user"),
        )
        sociallogin.state = {"process": "connect", "data": data}
        return request, sociallogin

    def test_successful_link_uses_allauth_connect_without_enabling_login(self):
        request, sociallogin = self.make_request_and_sociallogin()
        before_count = get_user_model().objects.count()
        role_before = self.user.role
        password_before = self.user.password
        sociallogin.account._provider = SimpleNamespace()

        with patch(
            "allauth.socialaccount.adapter.get_adapter"
        ) as get_social_adapter:
            get_social_adapter.return_value.send_notification_mail.return_value = None
            self.adapter.pre_social_login(request, sociallogin)
            result = do_connect(request, sociallogin)

        self.assertTrue(result[0])
        self.assertEqual(
            SocialAccount.objects.get(provider="google", uid="google-sub-123").user_id,
            self.user.pk,
        )
        self.assertEqual(get_user_model().objects.count(), before_count)
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, role_before)
        self.assertEqual(self.user.password, password_before)
        self.assertFalse(self.user.google_login_enabled)
        self.assertNotIn(GOOGLE_LINK_SESSION_KEY, request.session)

    def test_missing_and_expired_reauthentication_are_rejected(self):
        request, sociallogin = self.make_request_and_sociallogin(authorization={})
        with self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(request, sociallogin)

        request, sociallogin = self.make_request_and_sociallogin(
            authorization={
                "user_id": self.user.pk,
                "nonce": "single-use-nonce",
                "expires_at": int(time.time()) - 1,
            }
        )
        with self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(request, sociallogin)

    def test_nonce_is_bound_to_session_user(self):
        request, sociallogin = self.make_request_and_sociallogin()
        request.user = self.other_user
        with self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(request, sociallogin)

    def test_existing_google_identity_on_another_user_is_rejected(self):
        existing = SocialAccount.objects.create(
            provider="google",
            uid="google-sub-123",
            user=self.other_user,
            extra_data={"sub": "google-sub-123"},
        )
        request, sociallogin = self.make_request_and_sociallogin(
            social_user=self.other_user,
        )
        with self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(request, sociallogin)

        existing.refresh_from_db()
        self.assertEqual(existing.user_id, self.other_user.pk)

    def test_matching_email_without_google_subject_does_not_link(self):
        request, sociallogin = self.make_request_and_sociallogin(
            extra_data={"email": "staff@example.edu", "email_verified": True},
            social_user=self.user,
        )
        with self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(request, sociallogin)
        self.assertFalse(
            SocialAccount.objects.filter(user=self.user, provider="google").exists()
        )

    def test_replay_is_rejected_after_authorization_is_consumed(self):
        request, sociallogin = self.make_request_and_sociallogin()
        self.adapter.pre_social_login(request, sociallogin)
        with self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(request, sociallogin)

    def test_expired_oauth_state_cannot_link(self):
        expired = {
            "purpose": GOOGLE_LINK_STATE_PURPOSE,
            "user_id": self.user.pk,
            "nonce": "single-use-nonce",
            "expires_at": int(time.time()) - 1,
        }
        request, sociallogin = self.make_request_and_sociallogin(state_data=expired)
        with self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(request, sociallogin)

    def test_oauth_cancellation_clears_pending_authorization(self):
        request = self.factory.get("/accounts/3rdparty/login/cancelled/")
        request.session = {GOOGLE_LINK_SESSION_KEY: {"nonce": "pending"}}
        with patch(
            "accounts.views.allauth_login_cancelled",
            return_value=HttpResponseRedirect("/cancelled/"),
        ):
            response = google_link_cancelled(request)

        self.assertEqual(response.status_code, 302)
        self.assertNotIn(GOOGLE_LINK_SESSION_KEY, request.session)


class ExistingPasswordLoginTests(TestCase):
    def test_username_password_login_still_works(self):
        User.objects.create_user(
            username="password-staff",
            password="Valid-password-123!",
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        response = APIClient().post(
            reverse("auth-login"),
            {"username": "password-staff", "password": "Valid-password-123!"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["role"], User.Role.ACCOUNTANT)

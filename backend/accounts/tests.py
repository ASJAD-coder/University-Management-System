from datetime import timedelta

from django.contrib import admin
from django.contrib.auth import authenticate
from django.core.cache import cache
from django.test import TestCase
from django.test.client import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from academic.models import AcademicSession, Department, Program
from audit.models import AuditLog
from students.models import Student

from .models import LoginLockout, User


class AuthenticationApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.password = "Strong!Password-2026"
        self.super_admin = User.objects.create_user(
            username="auth-super-admin",
            password=self.password,
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        self.client = APIClient()

    def test_login_and_current_user_return_safe_account_data(self):
        response = self.client.post(
            "/api/auth/login/",
            {"username": self.super_admin.username, "password": self.password},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["role"], User.Role.SUPER_ADMIN)
        self.assertNotIn("password", response.data)
        self.assertNotIn("is_superuser", response.data)
        self.assertNotIn("is_staff", response.data)

        current_user = self.client.get("/api/auth/me/")
        self.assertEqual(current_user.status_code, 200)
        self.assertEqual(current_user.data["username"], self.super_admin.username)
        self.assertEqual(current_user.data["role"], User.Role.SUPER_ADMIN)
        self.assertNotIn("password", current_user.data)

    def test_login_rejects_invalid_credentials(self):
        response = self.client.post(
            "/api/auth/login/",
            {"username": self.super_admin.username, "password": "incorrect"},
            format="json",
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["detail"], "Invalid username or password.")
        self.assertEqual(response.data["attempts_remaining"], 4)

    def test_login_rejects_inactive_users(self):
        inactive_user = User.objects.create_user(
            username="inactive-account",
            password=self.password,
            is_active=False,
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )

        response = self.client.post(
            "/api/auth/login/",
            {"username": inactive_user.username, "password": self.password},
            format="json",
        )

        self.assertEqual(response.status_code, 401)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_rejects_users_without_an_authorized_role(self):
        unauthorized_user = User.objects.create_user(
            username="unsupported-role",
            password=self.password,
            is_staff=True,
            role="STUDENT",
        )

        response = self.client.post(
            "/api/auth/login/",
            {"username": unauthorized_user.username, "password": self.password},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_rejects_accounts_without_staff_status(self):
        non_staff_user = User.objects.create_user(
            username="non-staff-account",
            password=self.password,
            is_staff=False,
            role=User.Role.ACCOUNTANT,
        )

        response = self.client.post(
            "/api/auth/login/",
            {"username": non_staff_user.username, "password": self.password},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_invalidates_the_session(self):
        self.client.force_login(self.super_admin)

        response = self.client.post("/api/auth/logout/", format="json")

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 403)

    def test_csrf_is_required_for_login_and_logout(self):
        client = APIClient(enforce_csrf_checks=True)
        credentials = {"username": self.super_admin.username, "password": self.password}

        rejected_login = client.post("/api/auth/login/", credentials, format="json")
        self.assertEqual(rejected_login.status_code, 403)

        csrf_response = client.get("/api/auth/me/")
        self.assertEqual(csrf_response.status_code, 403)
        csrf_token = client.cookies["csrftoken"].value
        accepted_login = client.post(
            "/api/auth/login/",
            credentials,
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(accepted_login.status_code, 200)

        rejected_logout = client.post("/api/auth/logout/", format="json")
        self.assertEqual(rejected_logout.status_code, 403)
        accepted_logout = client.post(
            "/api/auth/logout/",
            format="json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertEqual(accepted_logout.status_code, 200)

    def test_admin_site_is_limited_to_super_admin_role(self):
        request = RequestFactory().get("/admin/")
        request.user = self.super_admin
        self.assertTrue(admin.site.has_permission(request))

        accountant = User.objects.create_user(
            username="admin-site-accountant",
            password=self.password,
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        request.user = accountant
        self.assertFalse(admin.site.has_permission(request))


class StaffManagementApiTests(TestCase):
    def setUp(self):
        self.password = "Strong!Password-2026"
        self.super_admin = User.objects.create_user(
            username="staff-manager",
            password=self.password,
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        self.accountant = User.objects.create_user(
            username="staff-accountant",
            password=self.password,
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        self.client = APIClient()

    def staff_payload(self, **overrides):
        payload = {
            "username": "new-accountant",
            "email": "accountant@example.edu",
            "first_name": "New",
            "last_name": "Accountant",
            "role": User.Role.ACCOUNTANT,
            "is_active": True,
            "password": "Zebra!Orbit#9341",
        }
        payload.update(overrides)
        return payload

    def test_staff_management_requires_super_admin(self):
        self.assertEqual(self.client.get("/api/staff/").status_code, 403)

        self.client.force_authenticate(user=self.accountant)
        self.assertEqual(self.client.get("/api/staff/").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/staff/",
                self.staff_payload(),
                format="json",
            ).status_code,
            403,
        )

    def test_super_admin_can_create_update_and_delete_staff_without_exposing_passwords(self):
        self.client.force_authenticate(user=self.super_admin)
        created = self.client.post(
            "/api/staff/",
            self.staff_payload(),
            format="json",
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["role"], User.Role.ACCOUNTANT)
        self.assertNotIn("password", created.data)
        staff_user = User.objects.get(username="new-accountant")
        self.assertTrue(staff_user.is_staff)
        self.assertTrue(staff_user.check_password("Zebra!Orbit#9341"))
        self.assertFalse(staff_user.is_superuser)

        detail_url = f"/api/staff/{staff_user.pk}/"
        updated = self.client.patch(
            detail_url,
            {"role": User.Role.SUPER_ADMIN},
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["role"], User.Role.SUPER_ADMIN)
        self.assertNotIn("password", updated.data)

        deleted = self.client.delete(detail_url)
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(User.objects.filter(pk=staff_user.pk).exists())

    def test_staff_creation_requires_a_password(self):
        self.client.force_authenticate(user=self.super_admin)
        payload = self.staff_payload()
        payload.pop("password")

        response = self.client.post("/api/staff/", payload, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)


class FinancialAuthorizationApiTests(TestCase):
    def setUp(self):
        self.accountant = User.objects.create_user(
            username="financial-accountant",
            password="Strong!Password-2026",
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        self.super_admin = User.objects.create_user(
            username="financial-super-admin",
            password="Strong!Password-2026",
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        self.client = APIClient()

    def test_only_authorized_roles_can_access_financial_lists(self):
        endpoints = ("/api/fee-components/", "/api/payments/")
        for endpoint in endpoints:
            with self.subTest(endpoint=endpoint, role="anonymous"):
                self.assertIn(self.client.get(endpoint).status_code, (401, 403))

        for role_user in (self.accountant, self.super_admin):
            self.client.force_authenticate(user=role_user)
            for endpoint in endpoints:
                with self.subTest(endpoint=endpoint, role=role_user.role):
                    self.assertEqual(self.client.get(endpoint).status_code, 200)

        unauthorized_user = User.objects.create_user(
            username="financial-disabled-staff",
            password="Strong!Password-2026",
            is_staff=False,
            role=User.Role.ACCOUNTANT,
        )
        self.client.force_authenticate(user=unauthorized_user)
        for endpoint in endpoints:
            with self.subTest(endpoint=endpoint, role="not-staff"):
                self.assertEqual(self.client.get(endpoint).status_code, 403)


class LoginLockoutTests(TestCase):
    password = "Strong!Password-2026"

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="lockout-user",
            password=self.password,
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        self.client = APIClient()

    def attempt(self, password, username="lockout-user"):
        return self.client.post(
            "/api/auth/login/",
            {"username": username, "password": password},
            format="json",
        )

    def test_five_wrong_passwords_lock_the_account_even_for_the_right_password(self):
        for expected_remaining in (4, 3, 2, 1):
            response = self.attempt("wrong-password")
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.data["attempts_remaining"], expected_remaining)

        fifth = self.attempt("wrong-password")
        self.assertEqual(fifth.status_code, 429)
        self.assertIn("temporarily locked", fifth.data["detail"])
        self.assertEqual(fifth["Retry-After"], str(fifth.data["retry_after_seconds"]))

        correct_while_locked = self.attempt(self.password)
        self.assertEqual(correct_while_locked.status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.ACCOUNT_LOCKED,
                actor_username="lockout-user",
            ).exists()
        )

    def test_lock_also_blocks_other_sign_in_paths(self):
        for _ in range(5):
            self.attempt("wrong-password")
        self.assertIsNone(authenticate(username="lockout-user", password=self.password))

    def test_lock_expires_after_the_lockout_window(self):
        for _ in range(5):
            self.attempt("wrong-password")
        LoginLockout.objects.filter(username="lockout-user").update(
            locked_until=timezone.now() - timedelta(seconds=1)
        )
        response = self.attempt(self.password)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(LoginLockout.objects.filter(username="lockout-user").exists())

    def test_successful_sign_in_resets_the_failure_counter(self):
        self.attempt("wrong-password")
        self.attempt("wrong-password")
        self.assertEqual(self.attempt(self.password).status_code, 200)
        self.client.post("/api/auth/logout/", format="json")
        self.assertEqual(self.attempt("wrong-password").data["attempts_remaining"], 4)

    def test_unknown_usernames_lock_identically_so_accounts_cannot_be_discovered(self):
        responses = [self.attempt("wrong-password", username="nobody-here") for _ in range(5)]
        self.assertEqual([r.status_code for r in responses], [401, 401, 401, 401, 429])

    def test_username_case_does_not_bypass_the_lock(self):
        for _ in range(5):
            self.attempt("wrong-password")
        self.assertEqual(self.attempt(self.password, username="LOCKOUT-USER").status_code, 429)

    def test_successful_and_failed_sign_ins_are_audited_with_ip(self):
        self.attempt("wrong-password")
        self.attempt(self.password)
        failed = AuditLog.objects.get(action=AuditLog.Action.LOGIN_FAILED)
        success = AuditLog.objects.get(action=AuditLog.Action.LOGIN)
        self.assertEqual(failed.actor_username, "lockout-user")
        self.assertEqual(success.actor_id, self.user.pk)
        self.assertEqual(success.ip_address, "127.0.0.1")

    def test_super_admin_can_unlock_a_locked_account(self):
        for _ in range(5):
            self.attempt("wrong-password")
        admin_user = User.objects.create_user(
            username="unlocking-admin",
            password=self.password,
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        admin_client = APIClient()
        admin_client.force_authenticate(user=admin_user)
        self.assertTrue(admin_client.get(f"/api/staff/{self.user.pk}/").data["is_locked"])
        response = admin_client.post(f"/api/staff/{self.user.pk}/unlock/")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_locked"])
        self.assertEqual(self.attempt(self.password).status_code, 200)

    def test_passwords_are_hashed_with_argon2(self):
        self.user.refresh_from_db()
        self.assertTrue(self.user.password.startswith("argon2$argon2id$"))


class ChangePasswordTests(TestCase):
    password = "Strong!Password-2026"
    new_password = "Fresh#Harbor-7731"

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="password-changer",
            password=self.password,
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        self.client = APIClient()
        self.client.post(
            "/api/auth/login/",
            {"username": self.user.username, "password": self.password},
            format="json",
        )

    def change(self, current, new, confirm=None):
        return self.client.post(
            "/api/auth/change-password/",
            {
                "current_password": current,
                "new_password": new,
                "confirm_password": confirm if confirm is not None else new,
            },
            format="json",
        )

    def test_user_can_change_password_and_stay_signed_in(self):
        response = self.change(self.password, self.new_password)
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.new_password))
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)
        self.assertTrue(
            AuditLog.objects.filter(action=AuditLog.Action.PASSWORD_CHANGED).exists()
        )

    def test_wrong_current_password_is_rejected(self):
        response = self.change("not-my-password", self.new_password)
        self.assertEqual(response.status_code, 400)
        self.assertIn("current_password", response.data)

    def test_weak_or_mismatched_new_passwords_are_rejected(self):
        self.assertIn("new_password", self.change(self.password, "short").data)
        self.assertIn("new_password", self.change(self.password, "password123").data)
        self.assertIn(
            "confirm_password",
            self.change(self.password, self.new_password, "Different#Value-1").data,
        )

    def test_other_sessions_are_signed_out_after_a_password_change(self):
        other_device = APIClient()
        other_device.post(
            "/api/auth/login/",
            {"username": self.user.username, "password": self.password},
            format="json",
        )
        self.assertEqual(other_device.get("/api/auth/me/").status_code, 200)
        self.change(self.password, self.new_password)
        self.assertEqual(other_device.get("/api/auth/me/").status_code, 403)


class StaffSafeguardTests(TestCase):
    password = "Strong!Password-2026"

    def setUp(self):
        self.admin = User.objects.create_user(
            username="only-admin",
            password=self.password,
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def test_admin_cannot_demote_deactivate_or_delete_themselves(self):
        url = f"/api/staff/{self.admin.pk}/"
        self.assertEqual(self.client.patch(url, {"role": User.Role.ACCOUNTANT}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"is_active": False}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 400)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, User.Role.SUPER_ADMIN)
        self.assertTrue(self.admin.is_active)

    def test_deactivated_admin_loses_access_and_another_admin_can_be_demoted(self):
        second_admin = User.objects.create_user(
            username="second-admin",
            password=self.password,
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        second_client = APIClient()
        second_client.force_login(second_admin)
        self.assertEqual(
            self.client.patch(
                f"/api/staff/{second_admin.pk}/", {"is_active": False}, format="json"
            ).status_code,
            200,
        )
        self.assertEqual(second_client.get("/api/staff/").status_code, 403)
        self.assertEqual(
            self.client.patch(
                f"/api/staff/{second_admin.pk}/", {"role": User.Role.ACCOUNTANT}, format="json"
            ).status_code,
            200,
        )

    def test_new_staff_are_never_django_superusers_and_changes_are_audited(self):
        response = self.client.post(
            "/api/staff/",
            {
                "username": "audited-accountant",
                "role": User.Role.ACCOUNTANT,
                "password": "Zebra!Orbit#9341",
                "is_superuser": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        created = User.objects.get(username="audited-accountant")
        self.assertFalse(created.is_superuser)
        entry = AuditLog.objects.get(action=AuditLog.Action.CREATE, object_id=str(created.pk))
        self.assertEqual(entry.actor_id, self.admin.pk)
        self.assertNotIn("Zebra", entry.summary)

    def test_deleting_a_record_in_use_returns_a_clear_error_not_a_crash(self):
        session = AcademicSession.objects.create(name="2026-2030", start_year=2026, end_year=2030)
        department = Department.objects.create(name="Computing", code="COMP")
        program = Program.objects.create(
            name="Computer Science", code="CS", department=department, duration_years=4
        )
        Student.objects.create(
            student_id="STU-IN-USE",
            first_name="In",
            last_name="Use",
            program=program,
            academic_session=session,
            admission_date="2026-09-01",
        )
        response = self.client.delete(f"/api/programs/{program.pk}/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("cannot be deleted", response.data["detail"])
        self.assertTrue(Program.objects.filter(pk=program.pk).exists())


class AuditLogApiTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="audit-admin", password="x", is_staff=True, role=User.Role.SUPER_ADMIN
        )
        self.accountant = User.objects.create_user(
            username="audit-accountant", password="x", is_staff=True, role=User.Role.ACCOUNTANT
        )
        self.client = APIClient()

    def test_only_super_admins_can_read_the_audit_log(self):
        self.client.force_authenticate(user=self.accountant)
        self.assertEqual(self.client.get("/api/audit-log/").status_code, 403)
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.get("/api/audit-log/").status_code, 200)

    def test_audit_log_is_read_only(self):
        entry = AuditLog.objects.create(action=AuditLog.Action.LOGIN, actor_username="someone")
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.delete(f"/api/audit-log/{entry.pk}/").status_code, 405)
        self.assertEqual(
            self.client.patch(f"/api/audit-log/{entry.pk}/", {"summary": "x"}, format="json").status_code,
            405,
        )
        with self.assertRaises(Exception):
            entry.summary = "tampered"
            entry.save()
        with self.assertRaises(Exception):
            entry.delete()

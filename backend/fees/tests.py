from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from unittest.mock import patch

from accounts.models import User
from academic.models import AcademicSession, Department, Program

from .models import FeeComponent, FeePackage, FeePackageItem


class FeeModelTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2026-2030",
            start_year=2026,
            end_year=2030,
        )
        department = Department.objects.create(name="Computing", code="COMP")
        self.program = Program.objects.create(
            name="Computer Science",
            code="CS",
            department=department,
            duration_years=4,
        )
        self.package = FeePackage.objects.create(
            name="Standard",
            program=self.program,
            academic_session=self.session,
        )

    def test_fee_component_creation_and_code_normalization(self):
        component = FeeComponent.objects.create(
            name="Tuition Fee",
            code=" tuition ",
            description="Annual tuition",
        )

        self.assertEqual(component.code, "TUITION")
        self.assertTrue(component.is_active)
        self.assertIsNotNone(component.created_at)

    def test_fee_component_code_is_unique(self):
        FeeComponent.objects.create(name="Tuition Fee", code="TUITION")

        with self.assertRaises(IntegrityError), transaction.atomic():
            FeeComponent.objects.create(name="Other tuition", code="tuition")

    def test_fee_component_name_is_validated_and_constrained(self):
        with self.assertRaises(ValidationError):
            FeeComponent(name="   ", code="TUITION").full_clean()

        with self.assertRaises(IntegrityError), transaction.atomic():
            FeeComponent.objects.create(name="", code="TUITION")

    def test_inactive_fee_component_remains_available_as_history(self):
        component = FeeComponent.objects.create(
            name="Registration Fee",
            code="REG",
            is_active=False,
        )
        item = FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=component,
            amount=Decimal("25.00"),
        )

        self.assertFalse(item.fee_component.is_active)
        self.assertTrue(FeePackageItem.objects.filter(pk=item.pk).exists())

    def test_fee_package_has_program_and_session_relationships(self):
        package = FeePackage.objects.get(pk=self.package.pk)

        self.assertEqual(package.program, self.program)
        self.assertEqual(package.academic_session, self.session)

    def test_active_package_name_is_unique_per_program_and_session(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            FeePackage.objects.create(
                name="Standard",
                program=self.program,
                academic_session=self.session,
            )

        other_department = Department.objects.create(
            name="Engineering",
            code="ENG",
        )
        other_program = Program.objects.create(
            name="Engineering",
            code="ENGR",
            department=other_department,
            duration_years=4,
        )
        other_package = FeePackage.objects.create(
            name="Standard",
            program=other_program,
            academic_session=self.session,
        )
        self.assertEqual(other_package.program, other_program)

    def test_inactive_same_name_package_can_be_replaced_without_losing_history(self):
        self.package.items.create(
            fee_component=FeeComponent.objects.create(name="Tuition Fee", code="TUITION"),
            amount=Decimal("100.00"),
        )
        self.package.is_active = False
        self.package.save()

        replacement = FeePackage.objects.create(
            name="Standard",
            program=self.program,
            academic_session=self.session,
        )

        self.assertFalse(FeePackage.objects.get(pk=self.package.pk).is_active)
        self.assertEqual(self.package.items.count(), 1)
        self.assertTrue(replacement.is_active)
        with self.assertRaises(IntegrityError), transaction.atomic():
            FeePackage.objects.create(
                name="Standard",
                program=self.program,
                academic_session=self.session,
            )

    def test_archived_package_and_items_are_immutable_at_database_level(self):
        item = FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=FeeComponent.objects.create(name="Tuition Fee", code="TUITION"),
            amount=Decimal("100.00"),
        )
        self.package.is_active = False
        self.package.save()

        with self.assertRaises(IntegrityError), transaction.atomic():
            FeePackage.objects.filter(pk=self.package.pk).update(name="Changed")
        with self.assertRaises(IntegrityError), transaction.atomic():
            FeePackageItem.objects.filter(pk=item.pk).update(
                amount=Decimal("200.00")
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            FeePackageItem.objects.filter(pk=item.pk).delete()

        self.package.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(self.package.name, "Standard")
        self.assertEqual(item.amount, Decimal("100.00"))

    def test_active_package_can_be_maintained_until_archived(self):
        component = FeeComponent.objects.create(name="Tuition Fee", code="TUITION")
        item = FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=component,
            amount=Decimal("100.00"),
        )
        item.amount = Decimal("125.00")
        item.save()
        self.package.description = "Revised before retirement"
        self.package.save()

        self.assertEqual(item.amount, Decimal("125.00"))
        self.assertEqual(self.package.description, "Revised before retirement")

    def test_fee_package_item_stores_decimal_and_allows_zero(self):
        component = FeeComponent.objects.create(name="Library Fee", code="LIB")
        item = FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=component,
            amount=Decimal("0.00"),
        )
        item.refresh_from_db()

        self.assertEqual(item.amount, Decimal("0.00"))
        self.assertIsInstance(item.amount, Decimal)

    def test_fee_package_item_rejects_negative_amount(self):
        component = FeeComponent.objects.create(name="Exam Fee", code="EXAM")
        item = FeePackageItem(
            fee_package=self.package,
            fee_component=component,
            amount=Decimal("-0.01"),
        )
        with self.assertRaises(ValidationError):
            item.full_clean()

        with self.assertRaises(IntegrityError), transaction.atomic():
            item.save()

    def test_fee_component_cannot_be_repeated_in_one_package(self):
        component = FeeComponent.objects.create(name="Enrollment Fee", code="ENR")
        FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=component,
            amount=Decimal("10.00"),
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            FeePackageItem.objects.create(
                fee_package=self.package,
                fee_component=component,
                amount=Decimal("15.00"),
            )

    def test_packages_are_never_deleted_and_referenced_components_are_protected(self):
        component = FeeComponent.objects.create(name="Library Fee", code="LIB")
        FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=component,
            amount=Decimal("10.00"),
        )

        with self.assertRaises(ValidationError):
            self.package.delete()
        with self.assertRaises(ProtectedError):
            component.delete()


class FeeApiTests(TestCase):
    def setUp(self):
        self.staff_user = User.objects.create_user(
            username="fee-api-staff",
            password="test-password",
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        self.accountant = User.objects.create_user(
            username="fee-api-accountant",
            password="test-password",
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        self.non_staff_user = User.objects.create_user(
            username="fee-api-user",
            password="test-password",
        )
        self.client = APIClient()
        self.session = AcademicSession.objects.create(
            name="2026-2030",
            start_year=2026,
            end_year=2030,
        )
        department = Department.objects.create(name="Computing", code="COMP")
        self.program = Program.objects.create(
            name="Computer Science",
            code="CS",
            department=department,
            duration_years=4,
        )
        self.component = FeeComponent.objects.create(
            name="Tuition Fee",
            code="TUITION",
        )
        self.package = FeePackage.objects.create(
            name="Standard",
            program=self.program,
            academic_session=self.session,
        )

    def authenticate_as_staff(self):
        self.client.force_authenticate(user=self.staff_user)

    def test_all_fee_endpoints_require_authentication(self):
        for endpoint in ("fee-component-list", "fee-package-list", "fee-package-item-list"):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(reverse(endpoint))
                self.assertIn(response.status_code, (401, 403))

    def test_all_fee_endpoints_deny_non_staff_users(self):
        self.client.force_authenticate(user=self.non_staff_user)
        for endpoint in ("fee-component-list", "fee-package-list", "fee-package-item-list"):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(reverse(endpoint))
                self.assertEqual(response.status_code, 403)

    def test_accountants_can_read_but_not_change_fee_setup(self):
        self.client.force_authenticate(user=self.accountant)
        for endpoint in ("fee-component-list", "fee-package-list", "fee-package-item-list"):
            with self.subTest(endpoint=endpoint):
                self.assertEqual(self.client.get(reverse(endpoint)).status_code, 200)
        self.assertEqual(
            self.client.post(
                reverse("fee-component-list"),
                {"name": "Library Fee", "code": "LIB"},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(
                reverse("fee-package-detail", args=[self.package.pk]),
                {"name": "Changed"},
                format="json",
            ).status_code,
            403,
        )

    def test_staff_can_create_update_and_delete_fee_component(self):
        self.authenticate_as_staff()
        response = self.client.post(
            reverse("fee-component-list"),
            {"name": "Examination Fee", "code": "exam"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        component_url = reverse("fee-component-detail", args=[response.data["id"]])

        response = self.client.patch(
            component_url,
            {"name": "Assessment Fee"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "Assessment Fee")

        response = self.client.delete(component_url)
        self.assertEqual(response.status_code, 204)

    def test_staff_can_create_and_filter_fee_packages(self):
        self.authenticate_as_staff()
        response = self.client.post(
            reverse("fee-package-list"),
            {
                "name": "International",
                "program": self.program.pk,
                "academic_session": self.session.pk,
                "description": "International fee structure",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)

        response = self.client.get(
            reverse("fee-package-list"),
            {"program": self.program.pk, "search": "International"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["name"], "International")

        package_url = reverse("fee-package-detail", args=[response.data[0]["id"]])
        response = self.client.patch(
            package_url,
            {"description": "Updated fee structure"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["description"], "Updated fee structure")

        response = self.client.delete(package_url)
        self.assertEqual(response.status_code, 400)

        response = self.client.patch(
            package_url,
            {"is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse("fee-package-list"),
            {
                "name": "International",
                "program": self.program.pk,
                "academic_session": self.session.pk,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)

    def test_package_api_rejects_duplicate_name_for_program_and_session(self):
        self.authenticate_as_staff()
        response = self.client.post(
            reverse("fee-package-list"),
            {
                "name": "Standard",
                "program": self.program.pk,
                "academic_session": self.session.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)

    def test_staff_can_create_update_and_delete_package_item(self):
        self.authenticate_as_staff()
        response = self.client.post(
            reverse("fee-package-item-list"),
            {
                "fee_package": self.package.pk,
                "fee_component": self.component.pk,
                "amount": "1250.50",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["amount"], "1250.50")
        list_response = self.client.get(reverse("fee-package-item-list"))
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.data), 1)
        self.assertEqual(list_response.data[0]["id"], response.data["id"])
        item_url = reverse("fee-package-item-detail", args=[response.data["id"]])

        duplicate_response = self.client.post(
            reverse("fee-package-item-list"),
            {
                "fee_package": self.package.pk,
                "fee_component": self.component.pk,
                "amount": "500.00",
            },
            format="json",
        )
        self.assertEqual(duplicate_response.status_code, 400)
        self.assertIn("fee_component", duplicate_response.data)

        response = self.client.patch(
            item_url,
            {"amount": "1300.00"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["amount"], "1300.00")

        response = self.client.delete(item_url)
        self.assertEqual(response.status_code, 204)

    def test_package_item_api_rejects_negative_amount_and_inactive_component(self):
        self.authenticate_as_staff()
        negative_response = self.client.post(
            reverse("fee-package-item-list"),
            {
                "fee_package": self.package.pk,
                "fee_component": self.component.pk,
                "amount": "-1.00",
            },
            format="json",
        )
        self.assertEqual(negative_response.status_code, 400)
        self.assertIn("amount", negative_response.data)

        self.component.is_active = False
        self.component.save()
        inactive_response = self.client.post(
            reverse("fee-package-item-list"),
            {
                "fee_package": self.package.pk,
                "fee_component": self.component.pk,
                "amount": "1.00",
            },
            format="json",
        )
        self.assertEqual(inactive_response.status_code, 400)
        self.assertIn("fee_component", inactive_response.data)

    def test_package_delete_with_items_returns_safe_validation_error(self):
        FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=self.component,
            amount=Decimal("100.00"),
        )
        self.authenticate_as_staff()

        response = self.client.delete(
            reverse("fee-package-detail", args=[self.package.pk])
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(FeePackage.objects.filter(pk=self.package.pk).count(), 1)

    def test_archived_package_and_items_cannot_be_changed_through_api(self):
        item = FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=self.component,
            amount=Decimal("100.00"),
        )
        self.authenticate_as_staff()
        package_url = reverse("fee-package-detail", args=[self.package.pk])
        archive_response = self.client.patch(
            package_url,
            {"is_active": False},
            format="json",
        )
        self.assertEqual(archive_response.status_code, 200)

        package_update = self.client.patch(
            package_url,
            {"description": "Should not change"},
            format="json",
        )
        self.assertEqual(package_update.status_code, 400)

        item_url = reverse("fee-package-item-detail", args=[item.pk])
        item_update = self.client.patch(
            item_url,
            {"amount": "200.00"},
            format="json",
        )
        self.assertEqual(item_update.status_code, 400)

        item_delete = self.client.delete(item_url)
        self.assertEqual(item_delete.status_code, 400)

    def test_database_uniqueness_races_return_validation_errors(self):
        self.authenticate_as_staff()
        test_cases = [
            (
                "fee-package-list",
                {
                    "name": "Race",
                    "program": self.program.pk,
                    "academic_session": self.session.pk,
                },
                "fees.views.FeePackageSerializer.create",
                "fee_package_name_unique_per_program_session",
            ),
            (
                "fee-package-item-list",
                {
                    "fee_package": self.package.pk,
                    "fee_component": self.component.pk,
                    "amount": "100.00",
                },
                "fees.views.FeePackageItemSerializer.create",
                "fee_package_component_unique",
            ),
            (
                "fee-component-list",
                {"name": "Race Fee", "code": "RACE"},
                "fees.views.FeeComponentSerializer.create",
                "fee_component_code_unique",
            ),
        ]

        for endpoint, payload, create_path, constraint_name in test_cases:
            with self.subTest(endpoint=endpoint):
                diagnostic = type(
                    "Diagnostic",
                    (),
                    {"constraint_name": constraint_name},
                )()
                cause = Exception("simulated database uniqueness conflict")
                cause.diag = diagnostic
                try:
                    raise IntegrityError(
                        "simulated concurrent uniqueness conflict"
                    ) from cause
                except IntegrityError as caught_error:
                    error_to_raise = caught_error
                with patch(create_path, side_effect=error_to_raise):
                    response = self.client.post(
                        reverse(endpoint),
                        payload,
                        format="json",
                    )
                self.assertEqual(response.status_code, 400)

from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User
from academic.models import AcademicSession, Department, Program
from students.models import Student

from .models import (
    FeeComponent,
    FeePackage,
    FeePackageItem,
    Installment,
    StudentFeeAssignment,
)
from .services import create_fee_assignment, create_installment


class InstallmentModelAndServiceTests(TestCase):
    def setUp(self):
        session = AcademicSession.objects.create(
            name="2030-2034",
            start_year=2030,
            end_year=2034,
        )
        department = Department.objects.create(name="Computing", code="COMP")
        program = Program.objects.create(
            name="Computer Science",
            code="CS",
            department=department,
            duration_years=4,
        )
        student = Student.objects.create(
            student_id="STU-INST-001",
            first_name="Jamie",
            last_name="Student",
            program=program,
            academic_session=session,
            admission_date=date(2030, 9, 1),
        )
        package = FeePackage.objects.create(
            name="Installment Package",
            program=program,
            academic_session=session,
        )
        for name, code, amount in (
            ("Tuition", "TUITION", "600.00"),
            ("Registration", "REG", "400.00"),
        ):
            component = FeeComponent.objects.create(name=name, code=code)
            FeePackageItem.objects.create(
                fee_package=package,
                fee_component=component,
                amount=Decimal(amount),
            )
        self.assignment = create_fee_assignment(
            student_id=student.pk,
            fee_package_id=package.pk,
        )

    def create_installment(self, **overrides):
        payload = {
            "student_fee_assignment_id": self.assignment.pk,
            "installment_number": 1,
            "amount": Decimal("300.00"),
            "voucher_issue_date": date(2030, 10, 1),
            "due_date": date(2030, 10, 15),
        }
        payload.update(overrides)
        return create_installment(**payload)

    def test_valid_installment_and_same_day_dates(self):
        installment = self.create_installment(
            voucher_issue_date=date(2030, 10, 10),
            due_date=date(2030, 10, 10),
        )

        self.assertEqual(installment.amount, Decimal("300.00"))
        self.assertEqual(installment.installment_number, 1)

    def test_installment_numbers_and_amounts_must_be_positive(self):
        with self.assertRaises(DjangoValidationError):
            self.create_installment(installment_number=0)
        with self.assertRaises(DjangoValidationError):
            self.create_installment(amount=Decimal("0.00"))
        with self.assertRaises(DjangoValidationError):
            self.create_installment(amount=Decimal("-1.00"))

    def test_database_rejects_invalid_number_amount_and_date(self):
        invalid_cases = [
            {"installment_number": 0, "amount": Decimal("1.00"),
             "voucher_issue_date": date(2030, 10, 1), "due_date": date(2030, 10, 1)},
            {"installment_number": 1, "amount": Decimal("0.00"),
             "voucher_issue_date": date(2030, 10, 1), "due_date": date(2030, 10, 1)},
            {"installment_number": 1, "amount": Decimal("-1.00"),
             "voucher_issue_date": date(2030, 10, 1), "due_date": date(2030, 10, 1)},
            {"installment_number": 1, "amount": Decimal("1.00"),
             "voucher_issue_date": date(2030, 10, 2), "due_date": date(2030, 10, 1)},
        ]
        for values in invalid_cases:
            with self.subTest(values=values):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Installment.objects.bulk_create(
                        [
                            Installment(
                                student_fee_assignment=self.assignment,
                                **values,
                            )
                        ]
                    )

    def test_duplicate_installment_number_is_rejected_by_database(self):
        self.create_installment()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Installment.objects.bulk_create(
                [
                    Installment(
                        student_fee_assignment=self.assignment,
                        installment_number=1,
                        amount=Decimal("100.00"),
                        voucher_issue_date=date(2030, 10, 1),
                        due_date=date(2030, 10, 2),
                    )
                ]
            )

    def test_due_before_issue_is_rejected_by_service(self):
        with self.assertRaises(DjangoValidationError):
            self.create_installment(
                voucher_issue_date=date(2030, 10, 2),
                due_date=date(2030, 10, 1),
            )

    def test_voided_assignment_cannot_receive_installment(self):
        self.assignment.void()
        with self.assertRaises(DjangoValidationError):
            self.create_installment()

    def test_database_rejects_installment_for_voided_assignment(self):
        self.assignment.void()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Installment.objects.bulk_create(
                [
                    Installment(
                        student_fee_assignment=self.assignment,
                        installment_number=1,
                        amount=Decimal("1.00"),
                        voucher_issue_date=date(2030, 10, 1),
                        due_date=date(2030, 10, 2),
                    )
                ]
            )

    def test_nonexistent_assignment_is_rejected(self):
        with self.assertRaises(DjangoValidationError):
            self.create_installment(student_fee_assignment_id=999999)

    def test_schedule_can_equal_but_cannot_exceed_assignment_total(self):
        self.create_installment(installment_number=1, amount=Decimal("300.00"))
        self.create_installment(installment_number=2, amount=Decimal("300.00"))
        self.create_installment(installment_number=3, amount=Decimal("400.00"))

        self.assertEqual(
            self.assignment.installments.aggregate(
                total=Sum("amount")
            )["total"],
            Decimal("1000.00"),
        )
        with self.assertRaises(DjangoValidationError):
            self.create_installment(installment_number=4, amount=Decimal("0.01"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Installment.objects.bulk_create(
                [
                    Installment(
                        student_fee_assignment=self.assignment,
                        installment_number=4,
                        amount=Decimal("0.01"),
                        voucher_issue_date=date(2030, 10, 1),
                        due_date=date(2030, 10, 2),
                    )
                ]
            )

    def test_multiple_installments_and_remaining_amount_are_derived(self):
        self.create_installment(installment_number=1, amount=Decimal("250.00"))
        second = self.create_installment(
            installment_number=2,
            amount=Decimal("300.00"),
        )
        self.assertEqual(
            second.student_fee_assignment.total_fee
            - self.assignment.installments.aggregate(
                total=Sum("amount")
            )["total"],
            Decimal("450.00"),
        )

    def test_installments_are_append_only_at_model_and_database_levels(self):
        installment = self.create_installment()
        installment.amount = Decimal("350.00")
        with self.assertRaises(DjangoValidationError):
            installment.save()
        with self.assertRaises(DjangoValidationError):
            installment.delete()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Installment.objects.filter(pk=installment.pk).update(
                amount=Decimal("350.00")
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Installment.objects.filter(pk=installment.pk).delete()

    def test_service_serializes_schedule_creation_on_assignment_lock(self):
        self.create_installment(installment_number=1, amount=Decimal("600.00"))
        with self.assertRaises(DjangoValidationError):
            self.create_installment(installment_number=2, amount=Decimal("400.01"))


class InstallmentApiTests(TestCase):
    def setUp(self):
        session = AcademicSession.objects.create(
            name="2030-2034",
            start_year=2030,
            end_year=2034,
        )
        department = Department.objects.create(name="Computing", code="COMP")
        program = Program.objects.create(
            name="Computer Science",
            code="CS",
            department=department,
            duration_years=4,
        )
        student = Student.objects.create(
            student_id="STU-INST-API",
            first_name="Alex",
            last_name="Example",
            program=program,
            academic_session=session,
            admission_date=date(2030, 9, 1),
        )
        package = FeePackage.objects.create(
            name="Installment Package",
            program=program,
            academic_session=session,
        )
        component = FeeComponent.objects.create(name="Tuition", code="TUITION")
        FeePackageItem.objects.create(
            fee_package=package,
            fee_component=component,
            amount=Decimal("1000.00"),
        )
        self.assignment = create_fee_assignment(
            student_id=student.pk,
            fee_package_id=package.pk,
        )
        self.accountant = User.objects.create_user(
            username="installment-accountant",
            password="test-password",
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        self.super_admin = User.objects.create_user(
            username="installment-super-admin",
            password="test-password",
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        self.non_staff = User.objects.create_user(
            username="installment-non-staff",
            password="test-password",
        )
        self.client = APIClient()

    def payload(self, **overrides):
        data = {
            "student_fee_assignment": self.assignment.pk,
            "installment_number": 1,
            "amount": "250.00",
            "voucher_issue_date": "2030-10-01",
            "due_date": "2030-10-15",
            "notes": "First installment",
        }
        data.update(overrides)
        return data

    def test_permissions_list_and_retrieve(self):
        endpoint = reverse("installment-list")
        self.assertIn(self.client.get(endpoint).status_code, (401, 403))

        self.client.force_authenticate(user=self.non_staff)
        self.assertEqual(self.client.get(endpoint).status_code, 403)

        self.client.force_authenticate(user=self.accountant)
        created = self.client.post(endpoint, self.payload(), format="json")
        self.assertEqual(created.status_code, 201)
        listed = self.client.get(endpoint)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.data), 1)
        detail = self.client.get(
            reverse("installment-detail", args=[created.data["id"]])
        )
        self.assertEqual(detail.status_code, 200)

    def test_both_staff_roles_can_create_installments(self):
        for number, user in enumerate(
            (self.accountant, self.super_admin),
            start=1,
        ):
            self.client.force_authenticate(user=user)
            response = self.client.post(
                reverse("installment-list"),
                self.payload(
                    student_fee_assignment=self.assignment.pk,
                    installment_number=number,
                ),
                format="json",
            )
            self.assertEqual(response.status_code, 201)

    def test_create_returns_assignment_financial_context(self):
        self.client.force_authenticate(user=self.accountant)
        response = self.client.post(
            reverse("installment-list"),
            self.payload(),
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["student_id"], "STU-INST-API")
        self.assertEqual(response.data["fee_package"], "Installment Package")
        self.assertEqual(response.data["program"], "Computer Science")
        self.assertEqual(response.data["academic_session"], "2030-2034")
        self.assertEqual(response.data["assignment_total"], Decimal("1000.00"))
        self.assertEqual(
            response.data["scheduled_installment_total"],
            Decimal("250.00"),
        )
        self.assertEqual(
            response.data["remaining_installment_capacity"],
            Decimal("750.00"),
        )

    def test_api_rejects_invalid_inputs_and_schedule_overflow(self):
        self.client.force_authenticate(user=self.accountant)
        endpoint = reverse("installment-list")
        invalid_payloads = [
            self.payload(student_fee_assignment=999999),
            self.payload(installment_number=0),
            self.payload(amount="0.00"),
            self.payload(amount="-1.00"),
            self.payload(
                voucher_issue_date="2030-10-02",
                due_date="2030-10-01",
            ),
            self.payload(unknown_total="1000.00"),
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.post(endpoint, payload, format="json")
                self.assertEqual(response.status_code, 400)

        oversized = self.client.post(
            endpoint,
            self.payload(amount="1000.01"),
            format="json",
        )
        self.assertEqual(oversized.status_code, 400)

    def test_api_duplicate_number_is_a_safe_validation_response(self):
        self.client.force_authenticate(user=self.accountant)
        endpoint = reverse("installment-list")
        first = self.client.post(endpoint, self.payload(), format="json")
        self.assertEqual(first.status_code, 201)
        duplicate = self.client.post(endpoint, self.payload(), format="json")
        self.assertEqual(duplicate.status_code, 400)
        self.assertTrue(
            "installment_number" in duplicate.data or "__all__" in duplicate.data
        )

    def test_update_and_delete_methods_are_not_exposed(self):
        self.client.force_authenticate(user=self.accountant)
        created = self.client.post(
            reverse("installment-list"),
            self.payload(),
            format="json",
        )
        detail = reverse("installment-detail", args=[created.data["id"]])
        self.assertEqual(
            self.client.patch(detail, {"amount": "300.00"}, format="json").status_code,
            405,
        )
        self.assertEqual(self.client.delete(detail).status_code, 405)

    def test_filtering_search_and_ordering_are_server_side_and_restricted(self):
        self.client.force_authenticate(user=self.accountant)
        endpoint = reverse("installment-list")
        first = self.client.post(endpoint, self.payload(), format="json")
        self.assertEqual(first.status_code, 201)
        response = self.client.get(
            endpoint,
            {
                "student_fee_assignment": self.assignment.pk,
                "search": "Alex",
                "ordering": "-amount",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

        no_results = self.client.get(
            endpoint,
            {"student_fee_assignment__status": StudentFeeAssignment.Status.VOIDED},
        )
        self.assertEqual(no_results.data, [])

        unapproved_order = self.client.get(endpoint, {"ordering": "notes"})
        self.assertEqual(unapproved_order.status_code, 200)

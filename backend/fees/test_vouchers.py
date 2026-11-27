from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from academic.models import AcademicSession, Department, Program
from students.models import Student

from .models import FeeComponent, FeePackage, FeePackageItem, Voucher
from .services import (
    create_fee_assignment,
    create_installment,
    issue_voucher,
    void_fee_assignment,
    void_voucher,
)


class VoucherTests(TestCase):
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
        self.student = Student.objects.create(
            student_id="STU-VOU-001",
            first_name="Ada",
            last_name="Student",
            program=self.program,
            academic_session=self.session,
            admission_date="2026-09-01",
        )
        self.package = FeePackage.objects.create(
            name="Standard",
            program=self.program,
            academic_session=self.session,
        )
        self.component = FeeComponent.objects.create(name="Tuition", code="TUITION")
        FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=self.component,
            amount=Decimal("1000.00"),
        )
        self.assignment = create_fee_assignment(
            student_id=self.student.pk,
            fee_package_id=self.package.pk,
        )
        self.installment = create_installment(
            student_fee_assignment_id=self.assignment.pk,
            installment_number=1,
            amount=Decimal("1000.00"),
            voucher_issue_date="2026-10-10",
            due_date="2026-10-30",
        )
        self.user = User.objects.create_user(
            username="voucher-admin",
            email="admin@example.com",
            password="StrongPass123!",
        )
        self.staff = User.objects.create_user(
            username="voucher-staff",
            email="staff@example.com",
            password="StrongPass123!",
            is_staff=True,
        )
        self.super_admin = User.objects.create_user(
            username="voucher-super-admin",
            email="super@example.com",
            password="StrongPass123!",
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        self.client = APIClient()

    def test_issue_voucher_copies_snapshot_values(self):
        voucher = issue_voucher(installment_id=self.installment.pk, reference="REF-001")

        self.assertTrue(voucher.voucher_number.startswith("V-"))
        self.assertEqual(voucher.installment_id, self.installment.pk)
        self.assertEqual(voucher.student_id, self.student.pk)
        self.assertEqual(voucher.amount_due, Decimal("1000.00"))
        self.assertEqual(voucher.issue_date, self.installment.voucher_issue_date)
        self.assertEqual(voucher.due_date, self.installment.due_date)
        self.assertEqual(voucher.reference, "REF-001")
        self.assertFalse(voucher.is_void)

    def test_duplicate_active_voucher_is_blocked(self):
        issue_voucher(installment_id=self.installment.pk, reference="REF-001")

        with self.assertRaises(ValidationError):
            issue_voucher(installment_id=self.installment.pk, reference="REF-002")

    def test_direct_voucher_insert_and_update_are_guarded(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Voucher.objects.create(
                voucher_number="V-999999",
                installment=self.installment,
                student=self.student,
                amount_due=Decimal("1000.00"),
                issue_date=self.installment.voucher_issue_date,
                due_date=self.installment.due_date,
            )

        voucher = issue_voucher(installment_id=self.installment.pk, reference="REF-DELTA")

        with self.assertRaises(IntegrityError), transaction.atomic():
            Voucher.objects.filter(pk=voucher.pk).update(
                is_void=True,
                void_reason="No reason",
                voided_at="2026-10-12T00:00:00Z",
                voided_by=self.user,
            )

    def test_assignment_with_active_voucher_cannot_be_voided(self):
        voucher = issue_voucher(installment_id=self.installment.pk, reference="REF-GUARD")
        assignment_id = self.installment.student_fee_assignment_id

        with self.assertRaises(ValidationError):
            void_fee_assignment(assignment_id=assignment_id)

        void_voucher(voucher_id=voucher.pk, void_reason="Issued in error", voided_by=self.user)
        voided = void_fee_assignment(assignment_id=assignment_id)
        self.assertEqual(voided.status, "VOIDED")

    def test_void_voucher_requires_reason_and_tracks_user(self):
        voucher = issue_voucher(installment_id=self.installment.pk, reference="REF-VOID")

        voided = void_voucher(
            voucher_id=voucher.pk,
            void_reason="Duplicate issuance",
            voided_by=self.user,
        )

        self.assertTrue(voided.is_void)
        self.assertEqual(voided.void_reason, "Duplicate issuance")
        self.assertEqual(voided.voided_by_id, self.user.pk)

    def test_voucher_api_staff_flow_and_filters(self):
        self.client.force_authenticate(user=self.staff)

        list_response = self.client.get("/api/vouchers/")
        self.assertEqual(list_response.status_code, 200)
        self.assertIsInstance(list_response.data, list)

        create_response = self.client.post(
            "/api/vouchers/",
            {"installment": self.installment.pk, "reference": "API-001"},
            format="json",
        )
        self.assertEqual(create_response.status_code, 201)
        voucher_id = create_response.data["id"]
        self.assertEqual(create_response.data["status"], "ACTIVE")

        duplicate_response = self.client.post(
            "/api/vouchers/",
            {"installment": self.installment.pk, "reference": "API-002"},
            format="json",
        )
        self.assertEqual(duplicate_response.status_code, 400)
        self.assertEqual(create_response.data["payment_status"], "UNPAID")
        self.assertEqual(create_response.data["balance"], "1000.00")

        accountant_void = self.client.post(
            f"/api/vouchers/{voucher_id}/void/",
            {"void_reason": "Duplicate issuance"},
            format="json",
        )
        self.assertEqual(accountant_void.status_code, 403)

        self.client.force_authenticate(user=self.super_admin)
        void_response = self.client.post(
            f"/api/vouchers/{voucher_id}/void/",
            {"void_reason": "Duplicate issuance"},
            format="json",
        )
        self.assertEqual(void_response.status_code, 200)
        self.assertTrue(void_response.data["is_void"])
        self.client.force_authenticate(user=self.staff)

        replacement_response = self.client.post(
            "/api/vouchers/",
            {"installment": self.installment.pk, "reference": "API-REPLACEMENT"},
            format="json",
        )
        self.assertEqual(replacement_response.status_code, 201)

        filtered_response = self.client.get(f"/api/vouchers/?student={self.student.pk}")
        self.assertEqual(filtered_response.status_code, 200)
        self.assertGreaterEqual(len(filtered_response.data), 1)

        search_response = self.client.get("/api/vouchers/?search=V-")
        self.assertEqual(search_response.status_code, 200)
        self.assertGreaterEqual(len(search_response.data), 1)

    def test_voucher_api_rejects_unauthenticated_and_non_staff_access(self):
        anonymous_response = self.client.post(
            "/api/vouchers/",
            {"installment": self.installment.pk, "reference": "API-ANON"},
            format="json",
        )
        self.assertEqual(anonymous_response.status_code, 403)

        self.client.force_authenticate(user=self.user)
        non_staff_response = self.client.get("/api/vouchers/")
        self.assertEqual(non_staff_response.status_code, 403)

        non_staff_create = self.client.post(
            "/api/vouchers/",
            {"installment": self.installment.pk, "reference": "API-NONSTAFF"},
            format="json",
        )
        self.assertEqual(non_staff_create.status_code, 403)



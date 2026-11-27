from decimal import Decimal

from django.urls import reverse
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from academic.models import AcademicSession, Department, Program, Semester
from fees.models import FeeComponent, FeePackage, FeePackageItem
from fees.services import (
    create_fee_assignment,
    create_installment,
    issue_voucher,
    void_voucher,
)
from payments.services import record_payment, void_payment
from students.models import Student


class FinancialReportApiTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2030-2034",
            start_year=2030,
            end_year=2034,
        )
        self.semester = Semester.objects.create(
            name="Year 1 Semester 1",
            number=1,
            academic_session=self.session,
        )
        department = Department.objects.create(name="Computing", code="COMP")
        self.program = Program.objects.create(
            name="Computer Science",
            code="CS",
            department=department,
            duration_years=4,
        )
        self.student = Student.objects.create(
            student_id="STU-REPORT-001",
            first_name="Amina",
            last_name="Example",
            program=self.program,
            academic_session=self.session,
            current_semester=self.semester,
            admission_date="2030-09-01",
        )
        self.staff = User.objects.create_user(
            username="report-accountant",
            email="report@example.com",
            password="test-password",
            is_staff=True,
        )
        self.non_staff = User.objects.create_user(
            username="report-nonstaff",
            email="user@example.com",
            password="test-password",
        )
        self.client = APIClient()

    def create_voucher(self):
        package = FeePackage.objects.create(
            name="Report Package",
            program=self.program,
            academic_session=self.session,
        )
        component = FeeComponent.objects.create(
            name="Tuition",
            code="REPORT-TUITION",
        )
        FeePackageItem.objects.create(
            fee_package=package,
            fee_component=component,
            amount=Decimal("1000.00"),
        )
        assignment = create_fee_assignment(
            student_id=self.student.pk,
            fee_package_id=package.pk,
        )
        installment = create_installment(
            student_fee_assignment_id=assignment.pk,
            installment_number=1,
            amount=Decimal("1000.00"),
            voucher_issue_date="2030-10-01",
            due_date="2030-10-20",
        )
        voucher = issue_voucher(installment_id=installment.pk)
        return assignment, voucher

    def test_staff_access_and_empty_report(self):
        url = reverse("financial-report")
        self.assertIn(self.client.get(url).status_code, (401, 403))

        self.client.force_authenticate(user=self.non_staff)
        self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_authenticate(user=self.staff)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["summary"]["assigned_fee_total"],
            "0.00",
        )
        self.assertEqual(response.data["summary"]["payments_collected_total"], "0.00")
        self.assertEqual(response.data["monthly_collections"], [])
        self.assertEqual(response.data["outstanding_records"], [])

    def test_partial_and_voided_payments_and_outstanding_balance(self):
        _, voucher = self.create_voucher()
        active_payment = record_payment(
            voucher_id=voucher.pk,
            amount=Decimal("300.00"),
            payment_date="2030-10-10",
        )
        voided_payment = record_payment(
            voucher_id=voucher.pk,
            amount=Decimal("100.00"),
            payment_date="2030-10-11",
        )
        void_payment(
            payment_id=voided_payment.pk,
            void_reason="Duplicate receipt",
            voided_by=self.staff,
        )

        self.client.force_authenticate(user=self.staff)
        response = self.client.get(reverse("financial-report"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["summary"]["assigned_fee_total"], "1000.00")
        self.assertEqual(response.data["summary"]["voucher_amount_total"], "1000.00")
        self.assertEqual(response.data["summary"]["payments_collected_total"], "300.00")
        self.assertEqual(response.data["summary"]["outstanding_voucher_balance"], "700.00")
        self.assertEqual(response.data["summary"]["valid_payment_count"], 1)
        self.assertEqual(response.data["outstanding_records"][0]["valid_payments_received"], "300.00")
        self.assertEqual(response.data["outstanding_records"][0]["outstanding_balance"], "700.00")
        self.assertEqual(response.data["monthly_collections"][0]["month"], "2030-10")
        self.assertEqual(response.data["monthly_collections"][0]["total"], "300.00")
        self.assertEqual(
            response.data["semester_financials"][0]["name"],
            self.semester.name,
        )
        self.assertEqual(
            response.data["academic_session_financials"][0]["name"],
            self.session.name,
        )

    def test_date_session_semester_and_student_filters(self):
        _, voucher = self.create_voucher()
        record_payment(
            voucher_id=voucher.pk,
            amount=Decimal("250.00"),
            payment_date="2030-10-10",
        )
        self.client.force_authenticate(user=self.staff)
        response = self.client.get(
            reverse("financial-report"),
            {
                "academic_session": self.session.pk,
                "semester": self.semester.pk,
                "student": self.student.pk,
                "date_from": "2030-10-10",
                "date_to": "2030-10-10",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["summary"]["payments_collected_total"], "250.00")
        self.assertEqual(response.data["summary"]["outstanding_voucher_balance"], "750.00")
        self.assertEqual(response.data["monthly_collections"][0]["month"], "2030-10")

        invalid_range = self.client.get(
            reverse("financial-report"),
            {"date_from": "2030-10-11", "date_to": "2030-10-10"},
        )
        self.assertEqual(invalid_range.status_code, 400)
        invalid_pair = self.client.get(
            reverse("financial-report"),
            {
                "academic_session": self.session.pk + 100,
                "unknown": "1",
            },
        )
        self.assertEqual(invalid_pair.status_code, 400)

    def test_student_history_returns_real_assignment_and_payment_records(self):
        _, voucher = self.create_voucher()
        record_payment(
            voucher_id=voucher.pk,
            amount=Decimal("125.50"),
            payment_date="2030-10-12",
            reference="BANK-REF",
        )
        self.client.force_authenticate(user=self.staff)
        response = self.client.get(
            reverse("student-financial-history"),
            {"student": self.student.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["student"]["student_id"], self.student.student_id)
        self.assertEqual(response.data["summary"]["payments_collected_total"], "125.50")
        self.assertEqual(response.data["assignments"][0]["snapshot_total"], "1000.00")
        self.assertEqual(response.data["vouchers"][0]["amount_due"], "1000.00")
        self.assertEqual(response.data["payments"][0]["amount"], "125.50")

    def test_voided_vouchers_are_excluded_from_issued_and_outstanding_totals(self):
        _, voucher = self.create_voucher()
        void_voucher(
            voucher_id=voucher.pk,
            void_reason="Duplicate voucher",
            voided_by=self.staff,
        )
        self.client.force_authenticate(user=self.staff)
        response = self.client.get(reverse("financial-report"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["summary"]["assigned_fee_total"], "1000.00")
        self.assertEqual(response.data["summary"]["voucher_amount_total"], "0.00")
        self.assertEqual(response.data["summary"]["outstanding_voucher_balance"], "0.00")
        self.assertEqual(response.data["outstanding_records"], [])

from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, connection, transaction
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
    StudentFeeAssignment,
    StudentFeeAssignmentItem,
)
from .services import create_fee_assignment, void_fee_assignment


class StudentFeeAssignmentTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2028-2032",
            start_year=2028,
            end_year=2032,
        )
        self.other_session = AcademicSession.objects.create(
            name="2029-2033",
            start_year=2029,
            end_year=2033,
        )
        department = Department.objects.create(name="Computing", code="COMP")
        other_department = Department.objects.create(
            name="Business",
            code="BUS",
        )
        self.program = Program.objects.create(
            name="Computer Science",
            code="CS",
            department=department,
            duration_years=4,
        )
        self.other_program = Program.objects.create(
            name="Business Administration",
            code="BBA",
            department=other_department,
            duration_years=4,
        )
        self.student = Student.objects.create(
            student_id="STU-FEE-001",
            first_name="Sam",
            last_name="Student",
            program=self.program,
            academic_session=self.session,
            admission_date="2028-09-01",
        )
        self.package = FeePackage.objects.create(
            name="Standard",
            program=self.program,
            academic_session=self.session,
        )
        self.tuition = FeeComponent.objects.create(
            name="Tuition",
            code="TUITION",
        )
        self.registration = FeeComponent.objects.create(
            name="Registration",
            code="REG",
        )
        FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=self.tuition,
            amount=Decimal("50000.00"),
        )
        FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=self.registration,
            amount=Decimal("5000.00"),
        )

    def assign(self, **kwargs):
        return create_fee_assignment(
            student_id=kwargs.pop("student_id", self.student.pk),
            fee_package_id=kwargs.pop("fee_package_id", self.package.pk),
            **kwargs,
        )

    def test_creation_copies_items_and_calculates_snapshot_total(self):
        assignment = self.assign()

        self.assertEqual(assignment.status, StudentFeeAssignment.Status.ACTIVE)
        self.assertTrue(assignment.snapshot_locked)
        self.assertEqual(assignment.items.count(), 2)
        self.assertEqual(assignment.total_fee, Decimal("55000.00"))
        tuition_snapshot = assignment.items.get(fee_component=self.tuition)
        self.assertEqual(tuition_snapshot.package_amount, Decimal("50000.00"))
        self.assertEqual(tuition_snapshot.amount, Decimal("50000.00"))
        self.assertEqual(tuition_snapshot.fee_component_name, "Tuition")
        self.assertEqual(tuition_snapshot.fee_component_code, "TUITION")

    def test_assignment_snapshot_and_total_do_not_follow_package_edits(self):
        assignment = self.assign()
        tuition_item = self.package.items.get(fee_component=self.tuition)
        tuition_item.amount = Decimal("60000.00")
        tuition_item.save()
        self.package.items.filter(fee_component=self.registration).delete()
        new_component = FeeComponent.objects.create(name="Library", code="LIB")
        FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=new_component,
            amount=Decimal("1200.00"),
        )

        assignment.refresh_from_db()
        tuition_snapshot = assignment.items.get(fee_component=self.tuition)
        self.assertEqual(tuition_snapshot.package_amount, Decimal("50000.00"))
        self.assertEqual(tuition_snapshot.amount, Decimal("50000.00"))
        self.assertEqual(assignment.total_fee, Decimal("55000.00"))
        self.assertEqual(assignment.items.count(), 2)

    def test_valid_override_preserves_package_amount_and_changes_total(self):
        assignment = self.assign(
            amount_overrides={str(self.tuition.pk): Decimal("48000.00")}
        )

        tuition_snapshot = assignment.items.get(fee_component=self.tuition)
        self.assertEqual(tuition_snapshot.package_amount, Decimal("50000.00"))
        self.assertEqual(tuition_snapshot.amount, Decimal("48000.00"))
        self.assertEqual(assignment.total_fee, Decimal("53000.00"))

    def test_unknown_or_invalid_overrides_fail_atomically(self):
        unknown_component = FeeComponent.objects.create(name="Other", code="OTHER")
        before_count = StudentFeeAssignment.objects.count()
        with self.assertRaises(DjangoValidationError):
            self.assign(
                amount_overrides={str(unknown_component.pk): Decimal("100.00")}
            )
        with self.assertRaises(DjangoValidationError):
            self.assign(
                amount_overrides={str(self.tuition.pk): Decimal("-1.00")}
            )
        with self.assertRaises(DjangoValidationError):
            self.assign(
                amount_overrides={str(self.tuition.pk): Decimal("1.001")}
            )

        self.assertEqual(StudentFeeAssignment.objects.count(), before_count)
        self.assertEqual(StudentFeeAssignmentItem.objects.count(), 0)

    def test_program_and_session_mismatches_are_rejected(self):
        other_program_package = FeePackage.objects.create(
            name="Business Package",
            program=self.other_program,
            academic_session=self.session,
        )
        different_session_package = FeePackage.objects.create(
            name="Next Session",
            program=self.program,
            academic_session=self.other_session,
        )
        for package in (other_program_package, different_session_package):
            FeePackageItem.objects.create(
                fee_package=package,
                fee_component=self.tuition,
                amount=Decimal("1.00"),
            )
            with self.subTest(package=package.pk):
                with self.assertRaises(DjangoValidationError):
                    self.assign(fee_package_id=package.pk)

        self.assertEqual(StudentFeeAssignment.objects.count(), 0)

    def test_archived_package_cannot_be_assigned_but_existing_assignment_survives(self):
        assignment = self.assign()
        self.package.is_active = False
        self.package.save()

        self.assertEqual(assignment.fee_package_id, self.package.pk)
        self.assertEqual(assignment.total_fee, Decimal("55000.00"))
        with self.assertRaises(DjangoValidationError):
            self.assign(student_id=Student.objects.create(
                student_id="STU-FEE-002",
                first_name="Pat",
                last_name="Student",
                program=self.program,
                academic_session=self.session,
                admission_date="2028-09-01",
            ).pk)

    def test_empty_package_is_rejected_without_partial_assignment(self):
        empty_package = FeePackage.objects.create(
            name="Empty",
            program=self.program,
            academic_session=self.session,
        )
        with self.assertRaises(DjangoValidationError):
            self.assign(fee_package_id=empty_package.pk)

        self.assertFalse(
            StudentFeeAssignment.objects.filter(fee_package=empty_package).exists()
        )

    def test_only_one_active_assignment_but_voided_history_can_remain(self):
        first = self.assign()
        with self.assertRaises(DjangoValidationError):
            self.assign()

        void_fee_assignment(assignment_id=first.pk)
        replacement = self.assign()
        self.assertEqual(first.status, StudentFeeAssignment.Status.ACTIVE)
        first.refresh_from_db()
        self.assertEqual(first.status, StudentFeeAssignment.Status.VOIDED)
        self.assertEqual(replacement.status, StudentFeeAssignment.Status.ACTIVE)
        self.assertEqual(
            StudentFeeAssignment.objects.filter(
                student=self.student,
                fee_package=self.package,
            ).count(),
            2,
        )

    def test_snapshot_items_cannot_be_changed_deleted_or_appended(self):
        assignment = self.assign()
        item = assignment.items.first()
        with self.assertRaises(DjangoValidationError):
            item.save()
        with self.assertRaises(DjangoValidationError):
            item.delete()

        with self.assertRaises(IntegrityError), transaction.atomic():
            StudentFeeAssignmentItem.objects.filter(pk=item.pk).update(
                amount=Decimal("1.00")
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            StudentFeeAssignmentItem.objects.filter(pk=item.pk).delete()
        with self.assertRaises(IntegrityError), transaction.atomic():
            StudentFeeAssignmentItem.objects.bulk_create(
                [
                    StudentFeeAssignmentItem(
                        assignment=assignment,
                        fee_component=FeeComponent.objects.create(
                            name="Extra",
                            code="EXTRA",
                        ),
                        fee_component_name="Extra",
                        fee_component_code="EXTRA",
                        package_amount=Decimal("1.00"),
                        amount=Decimal("1.00"),
                    )
                ]
            )

        self.assertEqual(assignment.items.count(), 2)

    def test_snapshot_service_permission_is_restored_after_creation(self):
        self.assign()
        other_student = Student.objects.create(
            student_id="STU-FEE-006",
            first_name="Another",
            last_name="Student",
            program=self.program,
            academic_session=self.session,
            admission_date="2028-09-01",
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            StudentFeeAssignment.objects.create(
                student=other_student,
                fee_package=self.package,
            )

    def test_assignment_relations_status_and_deletion_are_protected_in_database(self):
        assignment = self.assign()
        other_student = Student.objects.create(
            student_id="STU-FEE-003",
            first_name="Other",
            last_name="Student",
            program=self.program,
            academic_session=self.session,
            admission_date="2028-09-01",
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            StudentFeeAssignment.objects.filter(pk=assignment.pk).update(
                student=other_student
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            StudentFeeAssignment.objects.filter(pk=assignment.pk).delete()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Student.objects.filter(pk=self.student.pk).update(
                program=self.other_program
            )

        assignment.refresh_from_db()
        assignment.void()
        with self.assertRaises(DjangoValidationError):
            assignment.status = StudentFeeAssignment.Status.ACTIVE
            assignment.save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            StudentFeeAssignment.objects.filter(pk=assignment.pk).update(
                status=StudentFeeAssignment.Status.ACTIVE
            )

    def test_database_trigger_rejects_incompatible_assignment_insert(self):
        incompatible_students = [
            Student.objects.create(
                student_id="STU-FEE-004",
                first_name="Program mismatch",
                last_name="Student",
                program=self.other_program,
                academic_session=self.session,
                admission_date="2028-09-01",
            ),
            Student.objects.create(
                student_id="STU-FEE-005",
                first_name="Session mismatch",
                last_name="Student",
                program=self.program,
                academic_session=self.other_session,
                admission_date="2028-09-01",
            ),
        ]
        for student in incompatible_students:
            with self.subTest(student=student.pk):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "SELECT set_config('app.allow_fee_assignment_snapshot', 'on', true)"
                        )
                    StudentFeeAssignment.objects.create(
                        student=student,
                        fee_package=self.package,
                    )

    def test_direct_orm_assignment_creation_requires_snapshot_service(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            StudentFeeAssignment.objects.create(
                student=self.student,
                fee_package=self.package,
            )

    def test_assignment_creation_is_atomic_when_snapshot_item_insert_fails(self):
        with patch(
            "fees.services.StudentFeeAssignmentItem.objects.bulk_create",
            side_effect=IntegrityError("simulated snapshot insert failure"),
        ):
            with self.assertRaises(IntegrityError):
                self.assign()

        self.assertEqual(StudentFeeAssignment.objects.count(), 0)
        self.assertEqual(StudentFeeAssignmentItem.objects.count(), 0)

    def test_database_rejects_incomplete_snapshot(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT set_config('app.allow_fee_assignment_snapshot', 'on', true)"
                )
            assignment = StudentFeeAssignment.objects.create(
                student=self.student,
                fee_package=self.package,
            )
            self.assertIsNotNone(assignment.pk)
            StudentFeeAssignment.objects.filter(pk=assignment.pk).update(
                snapshot_locked=True
            )

        self.assertEqual(StudentFeeAssignment.objects.count(), 0)


class StudentFeeAssignmentApiTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2028-2032",
            start_year=2028,
            end_year=2032,
        )
        department = Department.objects.create(name="Computing", code="COMP")
        self.program = Program.objects.create(
            name="Computer Science",
            code="CS",
            department=department,
            duration_years=4,
        )
        self.student = Student.objects.create(
            student_id="STU-API-001",
            first_name="Taylor",
            last_name="Example",
            program=self.program,
            academic_session=self.session,
            admission_date="2028-09-01",
        )
        self.package = FeePackage.objects.create(
            name="Standard",
            program=self.program,
            academic_session=self.session,
        )
        self.component = FeeComponent.objects.create(
            name="Tuition",
            code="TUITION",
        )
        FeePackageItem.objects.create(
            fee_package=self.package,
            fee_component=self.component,
            amount=Decimal("1200.00"),
        )
        self.super_admin = User.objects.create_user(
            username="fee-super-admin",
            password="test-password",
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        self.accountant = User.objects.create_user(
            username="fee-accountant",
            password="test-password",
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        self.non_staff = User.objects.create_user(
            username="fee-non-staff",
            password="test-password",
        )
        self.client = APIClient()

    def assignment_payload(self, **overrides):
        payload = {
            "student": self.student.pk,
            "fee_package": self.package.pk,
            "notes": "Initial assignment",
        }
        payload.update(overrides)
        return payload

    def test_assignment_endpoint_requires_auth_and_staff(self):
        url = reverse("student-fee-assignment-list")
        response = self.client.get(url)
        self.assertIn(response.status_code, (401, 403))

        self.client.force_authenticate(user=self.non_staff)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)

    def test_super_admin_and_accountant_can_create_and_read_assignments(self):
        for user in (self.super_admin, self.accountant):
            with self.subTest(role=user.role):
                self.client.force_authenticate(user=user)
                response = self.client.post(
                    reverse("student-fee-assignment-list"),
                    self.assignment_payload(),
                    format="json",
                )
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.data["student_id"], self.student.student_id)
                self.assertEqual(response.data["fee_package"], self.package.pk)
                self.assertEqual(response.data["total_fee"], Decimal("1200.00"))
                self.assertEqual(len(response.data["items"]), 1)

                detail_url = reverse(
                    "student-fee-assignment-detail",
                    args=[response.data["id"]],
                )
                self.assertEqual(self.client.get(detail_url).status_code, 200)
                void_url = reverse(
                    "student-fee-assignment-void",
                    args=[response.data["id"]],
                )
                if user.role == User.Role.ACCOUNTANT:
                    self.assertEqual(self.client.post(void_url).status_code, 403)
                    self.client.force_authenticate(user=self.super_admin)
                self.assertEqual(self.client.post(void_url).status_code, 200)
                self.client.force_authenticate(user=None)

    def test_api_accepts_controlled_override_and_preserves_original_amount(self):
        self.client.force_authenticate(user=self.accountant)
        response = self.client.post(
            reverse("student-fee-assignment-list"),
            self.assignment_payload(
                amount_overrides={str(self.component.pk): "1100.00"}
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["items"][0]["package_amount"], "1200.00")
        self.assertEqual(response.data["items"][0]["amount"], "1100.00")
        self.assertEqual(response.data["total_fee"], Decimal("1100.00"))

    def test_api_rejects_mismatches_archived_packages_and_bad_overrides(self):
        other_department = Department.objects.create(name="Business", code="BUS")
        other_session = AcademicSession.objects.create(
            name="2029-2033",
            start_year=2029,
            end_year=2033,
        )
        other_program = Program.objects.create(
            name="Business",
            code="BBA",
            department=other_department,
            duration_years=4,
        )
        other_package = FeePackage.objects.create(
            name="Business Package",
            program=other_program,
            academic_session=self.session,
        )
        FeePackageItem.objects.create(
            fee_package=other_package,
            fee_component=self.component,
            amount=Decimal("1.00"),
        )
        self.client.force_authenticate(user=self.accountant)

        mismatch = self.client.post(
            reverse("student-fee-assignment-list"),
            self.assignment_payload(fee_package=other_package.pk),
            format="json",
        )
        self.assertEqual(mismatch.status_code, 400)
        self.assertIn("fee_package", mismatch.data)

        wrong_session_package = FeePackage.objects.create(
            name="Next Session",
            program=self.program,
            academic_session=other_session,
        )
        FeePackageItem.objects.create(
            fee_package=wrong_session_package,
            fee_component=self.component,
            amount=Decimal("1.00"),
        )
        session_mismatch = self.client.post(
            reverse("student-fee-assignment-list"),
            self.assignment_payload(fee_package=wrong_session_package.pk),
            format="json",
        )
        self.assertEqual(session_mismatch.status_code, 400)
        self.assertIn("fee_package", session_mismatch.data)

        unknown_override = self.client.post(
            reverse("student-fee-assignment-list"),
            self.assignment_payload(amount_overrides={"999999": "10.00"}),
            format="json",
        )
        self.assertEqual(unknown_override.status_code, 400)
        self.assertIn("amount_overrides", unknown_override.data)

        negative_override = self.client.post(
            reverse("student-fee-assignment-list"),
            self.assignment_payload(
                amount_overrides={str(self.component.pk): "-1.00"}
            ),
            format="json",
        )
        self.assertEqual(negative_override.status_code, 400)
        self.assertIn("amount_overrides", negative_override.data)

        self.package.is_active = False
        self.package.save()
        archived = self.client.post(
            reverse("student-fee-assignment-list"),
            self.assignment_payload(),
            format="json",
        )
        self.assertEqual(archived.status_code, 400)
        self.assertIn("fee_package", archived.data)

    def test_duplicate_active_api_assignment_returns_safe_400_and_void_allows_reassignment(self):
        self.client.force_authenticate(user=self.accountant)
        url = reverse("student-fee-assignment-list")
        first = self.client.post(url, self.assignment_payload(), format="json")
        self.assertEqual(first.status_code, 201)

        duplicate = self.client.post(url, self.assignment_payload(), format="json")
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("fee_package", duplicate.data)

        void_url = reverse(
            "student-fee-assignment-void",
            args=[first.data["id"]],
        )
        self.client.force_authenticate(user=self.super_admin)
        voided = self.client.post(void_url)
        self.assertEqual(voided.status_code, 200)
        self.assertEqual(voided.data["status"], StudentFeeAssignment.Status.VOIDED)
        reassign = self.client.post(url, self.assignment_payload(), format="json")
        self.assertEqual(reassign.status_code, 201)

        reactivate = self.client.post(void_url)
        self.assertEqual(reactivate.status_code, 400)

    def test_assignment_filtering_and_search(self):
        self.client.force_authenticate(user=self.super_admin)
        self.client.post(
            reverse("student-fee-assignment-list"),
            self.assignment_payload(),
            format="json",
        )
        response = self.client.get(
            reverse("student-fee-assignment-list"),
            {"student__student_id": self.student.student_id, "search": "Taylor"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["student_id"], self.student.student_id)

    def test_browsable_api_renders_filter_form_and_preserves_filtering_and_permissions(self):
        self.client.force_authenticate(user=self.accountant)
        create_response = self.client.post(
            reverse("student-fee-assignment-list"),
            self.assignment_payload(),
            format="json",
        )
        self.assertEqual(create_response.status_code, 201)

        endpoint = reverse("student-fee-assignment-list")
        browser_response = self.client.get(
            endpoint,
            {"status": "ACTIVE"},
            HTTP_ACCEPT="text/html",
        )
        self.assertEqual(browser_response.status_code, 200)
        self.assertContains(browser_response, "Field filters")
        self.assertContains(browser_response, "student__student_id")

        filtered_response = self.client.get(
            endpoint,
            {"student__student_id": "not-a-student"},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(filtered_response.status_code, 200)
        self.assertEqual(filtered_response.data, [])

        self.client.force_authenticate(user=self.non_staff)
        denied_response = self.client.get(endpoint, HTTP_ACCEPT="text/html")
        self.assertEqual(denied_response.status_code, 403)

from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User
from academic.models import AcademicSession, Department, Program, Semester

from .models import Student


class StudentModelTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2026-2030",
            start_year=2026,
            end_year=2030,
        )
        self.other_session = AcademicSession.objects.create(
            name="2027-2031",
            start_year=2027,
            end_year=2031,
        )
        department = Department.objects.create(name="Computing", code="COMP")
        self.program = Program.objects.create(
            name="Computer Science",
            code="CS",
            department=department,
            duration_years=4,
        )
        self.semester = Semester.objects.create(
            name="Semester 1",
            number=1,
            academic_session=self.session,
        )
        self.other_semester = Semester.objects.create(
            name="Semester 1",
            number=1,
            academic_session=self.other_session,
        )

    def build_student(self, **overrides):
        values = {
            "student_id": "STU-001",
            "first_name": "Avery",
            "last_name": "Student",
            "program": self.program,
            "academic_session": self.session,
            "admission_date": date(2026, 9, 1),
        }
        values.update(overrides)
        return Student(**values)

    def test_status_defaults_to_active_and_semester_is_optional(self):
        student = self.build_student()
        student.full_clean()
        student.save()

        self.assertEqual(student.status, Student.Status.ACTIVE)
        self.assertIsNone(student.current_semester)

    def test_current_semester_must_belong_to_student_session(self):
        student = self.build_student(current_semester=self.other_semester)

        with self.assertRaises(ValidationError) as error:
            student.full_clean()

        self.assertIn("current_semester", error.exception.message_dict)

    def test_student_with_semester_from_same_session_persists(self):
        student = self.build_student(current_semester=self.semester)
        student.save()

        self.assertEqual(
            Student.objects.get(pk=student.pk).current_semester,
            self.semester,
        )

    def test_database_rejects_semester_from_another_session(self):
        student = self.build_student(current_semester=self.other_semester)

        with self.assertRaises(IntegrityError), transaction.atomic():
            student.save()

        self.assertFalse(
            Student.objects.filter(student_id=student.student_id).exists()
        )

    def test_database_prevents_moving_referenced_semester_to_another_session(self):
        self.build_student(current_semester=self.semester).save()
        self.semester.academic_session = self.other_session

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.semester.save()

        self.semester.refresh_from_db()
        self.assertEqual(self.semester.academic_session, self.session)

    def test_student_id_is_unique(self):
        self.build_student().save()

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.build_student().save()

    def test_email_and_phone_are_not_unique(self):
        self.build_student(
            student_id="STU-001",
            email="same@example.edu",
            phone="555-0100",
        ).save()
        self.build_student(
            student_id="STU-002",
            email="same@example.edu",
            phone="555-0100",
        ).save()

        self.assertEqual(Student.objects.count(), 2)

    def test_only_specified_status_values_are_valid(self):
        for status in Student.Status.values:
            with self.subTest(status=status):
                student = self.build_student(
                    student_id=f"STU-{status}",
                    status=status,
                )
                student.full_clean()

        invalid_student = self.build_student(status="PENDING")
        with self.assertRaises(ValidationError):
            invalid_student.full_clean()

    def test_deleting_referenced_academic_records_is_protected(self):
        self.build_student(current_semester=self.semester).save()

        with self.assertRaises(ProtectedError):
            self.program.delete()

        with self.assertRaises(ProtectedError):
            self.session.delete()

        with self.assertRaises(ProtectedError):
            self.semester.delete()


class StudentApiTests(TestCase):
    def setUp(self):
        staff_user = User.objects.create_user(
            username="student-api-staff",
            password="test-password",
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=staff_user)
        self.accountant = User.objects.create_user(
            username="student-api-accountant",
            password="Strong!Password-2026",
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        self.session = AcademicSession.objects.create(
            name="2026-2030",
            start_year=2026,
            end_year=2030,
        )
        self.other_session = AcademicSession.objects.create(
            name="2027-2031",
            start_year=2027,
            end_year=2031,
        )
        department = Department.objects.create(name="Computing", code="COMP")
        self.program = Program.objects.create(
            name="Computer Science",
            code="CS",
            department=department,
            duration_years=4,
        )
        self.semester = Semester.objects.create(
            name="Semester 1",
            number=1,
            academic_session=self.session,
        )
        self.other_semester = Semester.objects.create(
            name="Semester 1",
            number=1,
            academic_session=self.other_session,
        )

    def student_payload(self, **overrides):
        payload = {
            "student_id": "STU-API-001",
            "first_name": "Alex",
            "last_name": "Example",
            "email": "alex@example.edu",
            "phone": "555-0101",
            "program": self.program.pk,
            "academic_session": self.session.pk,
            "current_semester": self.semester.pk,
            "admission_date": "2026-09-01",
        }
        payload.update(overrides)
        return payload

    def test_student_endpoint_creates_student_record(self):
        response = self.client.post(
            reverse("student-list"),
            self.student_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        student = Student.objects.get(student_id="STU-API-001")
        self.assertEqual(student.status, Student.Status.ACTIVE)

    def test_serializer_rejects_semester_from_another_session(self):
        response = self.client.post(
            reverse("student-list"),
            self.student_payload(current_semester=self.other_semester.pk),
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("current_semester", response.data)

    def test_student_serializer_allows_same_email_and_phone(self):
        Student.objects.create(
            student_id="STU-API-EXISTING",
            first_name="Existing",
            last_name="Student",
            email="alex@example.edu",
            phone="555-0101",
            program=self.program,
            academic_session=self.session,
            admission_date=date(2026, 9, 1),
        )

        response = self.client.post(
            reverse("student-list"),
            self.student_payload(student_id="STU-API-002"),
            format="json",
        )

        self.assertEqual(response.status_code, 201)

    def test_student_endpoint_is_registered(self):
        response = self.client.get(reverse("student-list"))

        self.assertEqual(response.status_code, 200)

    def test_accountant_can_read_but_cannot_change_student_records(self):
        student = Student.objects.create(
            student_id="STU-ACCOUNTANT-001",
            first_name="Read",
            last_name="Only",
            program=self.program,
            academic_session=self.session,
            admission_date=date(2026, 9, 1),
        )
        self.client.force_authenticate(user=self.accountant)

        self.assertEqual(
            self.client.get(reverse("student-list")).status_code,
            200,
        )
        detail_url = reverse("student-detail", args=[student.pk])
        self.assertEqual(self.client.get(detail_url).status_code, 200)

        payload = self.student_payload(student_id="STU-DENIED-001")
        self.assertEqual(
            self.client.post(reverse("student-list"), payload, format="json").status_code,
            403,
        )
        self.assertEqual(
            self.client.put(detail_url, payload, format="json").status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(
                detail_url,
                {"first_name": "Changed"},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(self.client.delete(detail_url).status_code, 403)
        student.refresh_from_db()
        self.assertEqual(student.first_name, "Read")

    def test_super_admin_can_update_and_delete_student_records(self):
        student = Student.objects.create(
            student_id="STU-ADMIN-001",
            first_name="Original",
            last_name="Student",
            program=self.program,
            academic_session=self.session,
            admission_date=date(2026, 9, 1),
        )
        detail_url = reverse("student-detail", args=[student.pk])

        updated = self.client.patch(
            detail_url,
            {"first_name": "Updated"},
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["first_name"], "Updated")
        self.assertEqual(self.client.delete(detail_url).status_code, 204)
        self.assertFalse(Student.objects.filter(pk=student.pk).exists())

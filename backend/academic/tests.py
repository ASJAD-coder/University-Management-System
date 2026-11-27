from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User

from .models import AcademicSession, Department, Program, Semester


class AcademicSessionTests(TestCase):
    def test_end_year_must_follow_start_year(self):
        session = AcademicSession(
            name="Invalid session",
            start_year=2028,
            end_year=2028,
        )

        with self.assertRaises(ValidationError) as error:
            session.full_clean()

        self.assertIn("end_year", error.exception.message_dict)

    def test_database_rejects_nonpositive_and_reversed_years(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            AcademicSession.objects.create(
                name="Reversed years",
                start_year=2028,
                end_year=2027,
            )

        with self.assertRaises(IntegrityError), transaction.atomic():
            AcademicSession.objects.create(
                name="Zero year",
                start_year=0,
                end_year=2028,
            )

    def test_session_name_is_unique(self):
        AcademicSession.objects.create(
            name="2028-2032",
            start_year=2028,
            end_year=2032,
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            AcademicSession.objects.create(
                name="2028-2032",
                start_year=2030,
                end_year=2034,
            )

    def test_sessions_are_ordered_by_newest_start_year(self):
        older = AcademicSession.objects.create(
            name="Older",
            start_year=2024,
            end_year=2028,
        )
        newer = AcademicSession.objects.create(
            name="Newer",
            start_year=2028,
            end_year=2032,
        )

        self.assertEqual(list(AcademicSession.objects.all()), [newer, older])


class SemesterTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2026-2030",
            start_year=2026,
            end_year=2030,
        )

    def test_semester_number_is_unique_within_session(self):
        Semester.objects.create(
            name="First semester",
            number=1,
            academic_session=self.session,
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            Semester.objects.create(
                name="Another first semester",
                number=1,
                academic_session=self.session,
            )

    def test_database_rejects_nonpositive_semester_number(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Semester.objects.create(
                name="Zero",
                number=0,
                academic_session=self.session,
            )

    def test_academic_session_deletion_is_protected(self):
        Semester.objects.create(
            name="First semester",
            number=1,
            academic_session=self.session,
        )

        with self.assertRaises(ProtectedError):
            self.session.delete()


class DepartmentAndProgramTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(
            name="Computing",
            code="COMP",
        )

    def test_department_code_is_normalized_on_save(self):
        department = Department.objects.create(
            name="Engineering",
            code="  eng ",
        )

        self.assertEqual(department.code, "ENG")

    def test_department_name_and_code_are_unique(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Department.objects.create(name="Computing", code="OTHER")

        with self.assertRaises(IntegrityError), transaction.atomic():
            Department.objects.create(name="Other", code="COMP")

    def test_program_code_is_normalized_and_unique(self):
        program = Program.objects.create(
            name="Computer Science",
            code=" cs ",
            department=self.department,
            duration_years=4,
        )
        self.assertEqual(program.code, "CS")

        with self.assertRaises(IntegrityError), transaction.atomic():
            Program.objects.create(
                name="Other Computer Science",
                code="cs",
                department=self.department,
                duration_years=4,
            )

    def test_program_name_is_unique_within_department(self):
        Program.objects.create(
            name="Computer Science",
            code="CS",
            department=self.department,
            duration_years=4,
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            Program.objects.create(
                name="Computer Science",
                code="CS2",
                department=self.department,
                duration_years=3,
            )

    def test_program_duration_must_be_positive(self):
        program = Program(
            name="Invalid",
            code="INVALID",
            department=self.department,
            duration_years=0,
        )

        with self.assertRaises(ValidationError):
            program.full_clean()

    def test_department_deletion_is_protected_by_program(self):
        Program.objects.create(
            name="Computer Science",
            code="CS",
            department=self.department,
            duration_years=4,
        )

        with self.assertRaises(ProtectedError):
            self.department.delete()


class AcademicApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        staff_user = User.objects.create_user(
            username="staff",
            password="test-password",
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        self.client.force_authenticate(user=staff_user)

    def test_super_admin_can_read_all_academic_and_student_endpoints(self):
        paths = (
            "academic-session-list",
            "semester-list",
            "department-list",
            "program-list",
            "student-list",
        )

        for path_name in paths:
            with self.subTest(path_name=path_name):
                response = self.client.get(reverse(path_name))
                self.assertEqual(response.status_code, 200)

    def test_both_staff_roles_can_read_academic_and_student_endpoints(self):
        paths = (
            "academic-session-list",
            "semester-list",
            "department-list",
            "program-list",
            "student-list",
        )

        for role in User.Role.values:
            user = User.objects.create_user(
                username=f"staff-{role.lower()}",
                password="test-password",
                is_staff=True,
                role=role,
            )
            self.client.force_authenticate(user=user)
            for path_name in paths:
                with self.subTest(role=role, path_name=path_name):
                    response = self.client.get(reverse(path_name))
                    self.assertEqual(response.status_code, 200)

    def test_accountant_can_read_but_cannot_change_academic_records(self):
        session = AcademicSession.objects.create(
            name="2028-2032",
            start_year=2028,
            end_year=2032,
        )
        accountant = User.objects.create_user(
            username="read-only-accountant",
            password="Strong!Password-2026",
            is_staff=True,
            role=User.Role.ACCOUNTANT,
        )
        self.client.force_authenticate(user=accountant)

        self.assertEqual(
            self.client.get(reverse("academic-session-list")).status_code,
            200,
        )
        detail_url = reverse("academic-session-detail", args=[session.pk])
        self.assertEqual(self.client.get(detail_url).status_code, 200)
        self.assertEqual(
            self.client.post(
                reverse("academic-session-list"),
                {"name": "Denied", "start_year": 2030, "end_year": 2034},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.put(
                detail_url,
                {"name": "Changed", "start_year": 2028, "end_year": 2032},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(detail_url, {"name": "Changed"}, format="json").status_code,
            403,
        )
        self.assertEqual(self.client.delete(detail_url).status_code, 403)

    def test_academic_session_endpoint_creates_valid_session(self):
        response = self.client.post(
            reverse("academic-session-list"),
            {
                "name": "2029-2033",
                "start_year": 2029,
                "end_year": 2033,
                "is_active": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            AcademicSession.objects.filter(name="2029-2033").exists()
        )

    def test_academic_session_endpoint_rejects_reversed_years(self):
        response = self.client.post(
            reverse("academic-session-list"),
            {
                "name": "Invalid years",
                "start_year": 2030,
                "end_year": 2029,
                "is_active": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("end_year", response.data)

    def test_department_api_normalizes_codes_and_rejects_duplicates(self):
        first_response = self.client.post(
            reverse("department-list"),
            {"name": "Computing", "code": " comp "},
            format="json",
        )
        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(first_response.data["code"], "COMP")

        duplicate_response = self.client.post(
            reverse("department-list"),
            {"name": "Computer Engineering", "code": "comp"},
            format="json",
        )
        self.assertEqual(duplicate_response.status_code, 400)
        self.assertIn("code", duplicate_response.data)

    def test_program_endpoint_rejects_duplicate_name_in_department(self):
        department = Department.objects.create(name="Computing", code="COMP")
        Program.objects.create(
            name="Computer Science",
            code="CS",
            department=department,
            duration_years=4,
        )

        response = self.client.post(
            reverse("program-list"),
            {
                "name": "Computer Science",
                "code": "CS2",
                "department": department.pk,
                "duration_years": 4,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)

    def test_unauthenticated_users_cannot_access_or_create_resources(self):
        self.client.force_authenticate(user=None)

        paths = (
            "academic-session-list",
            "semester-list",
            "department-list",
            "program-list",
            "student-list",
        )

        for path_name in paths:
            with self.subTest(path_name=path_name, method="GET"):
                response = self.client.get(reverse(path_name))
                self.assertIn(response.status_code, (401, 403))
            with self.subTest(path_name=path_name, method="POST"):
                response = self.client.post(reverse(path_name), {}, format="json")
                self.assertIn(response.status_code, (401, 403))

    def test_authenticated_non_staff_users_cannot_access_or_create_resources(self):
        non_staff_user = User.objects.create_user(
            username="non-staff",
            password="test-password",
            is_staff=False,
        )
        self.client.force_authenticate(user=non_staff_user)
        paths = (
            "academic-session-list",
            "semester-list",
            "department-list",
            "program-list",
            "student-list",
        )

        for path_name in paths:
            with self.subTest(path_name=path_name, method="GET"):
                response = self.client.get(reverse(path_name))
                self.assertEqual(response.status_code, 403)
            with self.subTest(path_name=path_name, method="POST"):
                response = self.client.post(reverse(path_name), {}, format="json")
                self.assertEqual(response.status_code, 403)

    def test_super_admin_can_complete_session_create_update_and_delete(self):
        create_response = self.client.post(
            reverse("academic-session-list"),
            {
                "name": "2032-2036",
                "start_year": 2032,
                "end_year": 2036,
            },
            format="json",
        )
        self.assertEqual(create_response.status_code, 201)

        session_id = create_response.data["id"]
        update_response = self.client.patch(
            reverse("academic-session-detail", args=[session_id]),
            {"is_active": False},
            format="json",
        )
        self.assertEqual(update_response.status_code, 200)
        self.assertFalse(update_response.data["is_active"])

        delete_response = self.client.delete(
            reverse("academic-session-detail", args=[session_id])
        )
        self.assertEqual(delete_response.status_code, 204)

import threading
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from accounts.models import User
from academic.models import AcademicSession, Department, Program
from fees.models import FeeComponent, FeePackage, FeePackageItem
from fees.services import create_fee_assignment, create_installment, issue_voucher, void_voucher
from students.models import Student

from .models import Payment
from .services import record_payment, void_payment


class PaymentTests(TestCase):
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
            student_id="STU-PAY-001",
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
            due_date="2026-10-20",
        )
        self.voucher = issue_voucher(
            installment_id=self.installment.pk,
            reference="REF-100",
        )
        self.staff = User.objects.create_user(
            username="acct-admin",
            email="acct@example.com",
            password="testpass123",
            is_staff=True,
        )
        self.non_staff = User.objects.create_user(
            username="non-admin",
            email="user@example.com",
            password="testpass123",
        )
        self.client = APIClient()

    def test_valid_payment_creation_and_balance(self):
        payment = record_payment(
            voucher_id=self.voucher.pk,
            amount=Decimal("400.00"),
            payment_date="2026-10-12",
            reference="TXN-001",
        )
        self.assertEqual(payment.amount, Decimal("400.00"))
        self.assertFalse(payment.is_void)
        self.assertEqual(self.voucher.valid_payment_total, Decimal("400.00"))

    def test_multiple_partial_payments_and_overpayment_is_rejected(self):
        record_payment(
            voucher_id=self.voucher.pk,
            amount=Decimal("400.00"),
            payment_date="2026-10-12",
        )
        record_payment(
            voucher_id=self.voucher.pk,
            amount=Decimal("300.00"),
            payment_date="2026-10-13",
        )
        self.assertEqual(self.voucher.valid_payment_total, Decimal("700.00"))
        with self.assertRaises(ValidationError):
            record_payment(
                voucher_id=self.voucher.pk,
                amount=Decimal("401.00"),
                payment_date="2026-10-14",
            )

    def test_payment_against_voided_voucher_rejected(self):
        void_voucher(
            voucher_id=self.voucher.pk,
            void_reason="Duplicate issuance",
            voided_by=self.staff,
        )
        with self.assertRaises(ValidationError):
            record_payment(
                voucher_id=self.voucher.pk,
                amount=Decimal("10.00"),
                payment_date="2026-10-14",
            )

    def test_invalid_zero_and_negative_amounts_are_rejected(self):
        with self.assertRaises(ValidationError):
            record_payment(
                voucher_id=self.voucher.pk,
                amount=Decimal("0.00"),
                payment_date="2026-10-12",
            )
        with self.assertRaises(ValidationError):
            record_payment(
                voucher_id=self.voucher.pk,
                amount=Decimal("-10.00"),
                payment_date="2026-10-12",
            )

    def test_void_payment_tracks_metadata_and_excludes_from_valid_totals(self):
        payment = record_payment(
            voucher_id=self.voucher.pk,
            amount=Decimal("400.00"),
            payment_date="2026-10-12",
        )
        voided = void_payment(
            payment_id=payment.pk,
            void_reason="Duplicate entry",
            voided_by=self.staff,
        )
        self.assertTrue(voided.is_void)
        self.assertEqual(voided.voided_by_id, self.staff.pk)
        self.assertEqual(self.voucher.valid_payment_total, Decimal("0.00"))

    def test_voiding_same_payment_twice_and_reactivation_are_blocked(self):
        payment = record_payment(
            voucher_id=self.voucher.pk,
            amount=Decimal("200.00"),
            payment_date="2026-10-12",
        )
        void_payment(
            payment_id=payment.pk,
            void_reason="Duplicate entry",
            voided_by=self.staff,
        )
        with self.assertRaises(ValidationError):
            void_payment(
                payment_id=payment.pk,
                void_reason="Again",
                voided_by=self.staff,
            )
        with self.assertRaises(IntegrityError):
            Payment.objects.filter(pk=payment.pk).update(is_void=False)

    def test_payment_is_immutable_and_not_hard_deleted(self):
        payment = record_payment(
            voucher_id=self.voucher.pk,
            amount=Decimal("200.00"),
            payment_date="2026-10-12",
        )
        with self.assertRaises(IntegrityError):
            Payment.objects.filter(pk=payment.pk).update(amount=Decimal("500.00"))
        with self.assertRaises(ValidationError):
            payment.delete()

    def test_voucher_with_valid_payment_cannot_be_voided(self):
        record_payment(
            voucher_id=self.voucher.pk,
            amount=Decimal("100.00"),
            payment_date="2026-10-12",
        )
        with self.assertRaises(ValidationError):
            void_voucher(
                voucher_id=self.voucher.pk,
                void_reason="Duplicate",
                voided_by=self.staff,
            )

    def test_payment_api_staff_flow(self):
        self.client.force_authenticate(user=self.staff)
        list_response = self.client.get("/api/payments/")
        self.assertEqual(list_response.status_code, 200)

        create_response = self.client.post(
            "/api/payments/",
            {
                "voucher": self.voucher.pk,
                "amount": "400.00",
                "payment_date": "2026-10-12",
                "reference": "API-001",
                "notes": "Manual payment",
            },
            format="json",
        )
        self.assertEqual(create_response.status_code, 201)
        payment_id = create_response.data["id"]

        accountant_void = self.client.post(
            f"/api/payments/{payment_id}/void/",
            {"void_reason": "Entered in error"},
            format="json",
        )
        self.assertEqual(accountant_void.status_code, 403)

        super_admin = User.objects.create_user(
            username="payment-super-admin",
            password="testpass123",
            is_staff=True,
            role=User.Role.SUPER_ADMIN,
        )
        self.client.force_authenticate(user=super_admin)
        void_response = self.client.post(
            f"/api/payments/{payment_id}/void/",
            {"void_reason": "Entered in error"},
            format="json",
        )
        self.assertEqual(void_response.status_code, 200)
        self.assertTrue(void_response.data["is_void"])

    def test_payment_date_cannot_be_in_the_future(self):
        self.client.force_authenticate(user=self.staff)
        response = self.client.post(
            "/api/payments/",
            {"voucher": self.voucher.pk, "amount": "100.00", "payment_date": "2999-01-01"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("payment_date", response.data)

    def test_payment_api_requires_staff_and_rejects_lifecycle_fields(self):
        anonymous = self.client.post(
            "/api/payments/",
            {"voucher": self.voucher.pk, "amount": "100.00", "payment_date": "2026-10-12"},
            format="json",
        )
        self.assertEqual(anonymous.status_code, 403)

        self.client.force_authenticate(user=self.non_staff)
        denied = self.client.get("/api/payments/")
        self.assertEqual(denied.status_code, 403)

        self.client.force_authenticate(user=self.staff)
        rejected = self.client.post(
            "/api/payments/",
            {
                "voucher": self.voucher.pk,
                "amount": "100.00",
                "payment_date": "2026-10-12",
                "is_void": True,
            },
            format="json",
        )
        self.assertEqual(rejected.status_code, 400)

    def test_direct_database_write_cannot_exceed_voucher_total(self):
        payment = Payment(
            voucher=self.voucher,
            amount=Decimal("800.00"),
            payment_date="2026-10-12",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                payment.save()

    def test_payment_api_rejects_put_patch_and_delete(self):
        self.client.force_authenticate(user=self.staff)
        payment = record_payment(
            voucher_id=self.voucher.pk,
            amount=Decimal("150.00"),
            payment_date="2026-10-12",
            reference="API-DELETE",
        )

        for method, payload in (
            ("put", {"voucher": self.voucher.pk, "amount": "300.00", "payment_date": "2026-10-12"}),
            ("patch", {"amount": "300.00"}),
        ):
            response = getattr(self.client, method)(
                f"/api/payments/{payment.pk}/",
                payload,
                format="json",
            )
            self.assertEqual(response.status_code, 405)
            payment.refresh_from_db()
            self.assertEqual(payment.amount, Decimal("150.00"))

        delete_response = self.client.delete(f"/api/payments/{payment.pk}/")
        self.assertEqual(delete_response.status_code, 405)
        payment.refresh_from_db()
        self.assertEqual(payment.amount, Decimal("150.00"))


class PaymentConcurrencyTests(TransactionTestCase):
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
            student_id="STU-PAY-CONC-001",
            first_name="Ada",
            last_name="Concurrent",
            program=self.program,
            academic_session=self.session,
            admission_date="2026-09-01",
        )
        self.package = FeePackage.objects.create(
            name="Concurrent Package",
            program=self.program,
            academic_session=self.session,
        )
        self.component = FeeComponent.objects.create(name="Tuition", code="TUITION-C")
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
            due_date="2026-10-20",
        )
        self.voucher = issue_voucher(
            installment_id=self.installment.pk,
            reference="REF-CONC",
        )
        self.staff = User.objects.create_user(
            username="acct-admin-conc",
            email="conc@example.com",
            password="Password123!",
            is_staff=True,
        )

    def test_competing_payment_attempts_do_not_exceed_voucher_total(self):
        results = []
        barrier = threading.Barrier(2)

        def attempt_record(amount):
            conn = connections["default"]
            try:
                barrier.wait(timeout=10)
                with transaction.atomic():
                    payment = record_payment(
                        voucher_id=self.voucher.pk,
                        amount=amount,
                        payment_date="2026-10-12",
                        reference=f"TXN-{amount}",
                    )
                results.append({"success": True, "payment_id": payment.pk, "amount": amount})
            except Exception as exc:  # pragma: no cover - assertion path is the actual signal
                results.append({"success": False, "amount": amount, "error": type(exc).__name__})
            finally:
                conn.close()

        threads = [
            threading.Thread(target=attempt_record, args=(Decimal("700.00"),)),
            threading.Thread(target=attempt_record, args=(Decimal("700.00"),)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)

        self.assertFalse(any(thread.is_alive() for thread in threads), "Concurrent payment workers did not finish cleanly.")
        successful_attempts = [result for result in results if result["success"]]
        self.assertEqual(len(successful_attempts), 1, results)

        self.voucher.refresh_from_db()
        self.assertLessEqual(self.voucher.valid_payment_total, Decimal("1000.00"), results)
        self.assertEqual(self.voucher.valid_payment_total, Decimal("700.00"), results)

    def test_payment_creation_and_voucher_voiding_cannot_leave_invalid_state(self):
        results = []
        barrier = threading.Barrier(2)

        def attempt_payment():
            conn = connections["default"]
            try:
                barrier.wait(timeout=10)
                with transaction.atomic():
                    payment = record_payment(
                        voucher_id=self.voucher.pk,
                        amount=Decimal("400.00"),
                        payment_date="2026-10-12",
                        reference="TXN-RACE",
                    )
                results.append({"kind": "payment", "payment_id": payment.pk})
            except Exception as exc:
                results.append({"kind": "payment_error", "error": type(exc).__name__})
            finally:
                conn.close()

        def attempt_void():
            conn = connections["default"]
            try:
                barrier.wait(timeout=10)
                with transaction.atomic():
                    voucher = void_voucher(
                        voucher_id=self.voucher.pk,
                        void_reason="Race check",
                        voided_by=self.staff,
                    )
                results.append({"kind": "voucher_void", "voucher_id": voucher.pk})
            except Exception as exc:
                results.append({"kind": "voucher_void_error", "error": type(exc).__name__})
            finally:
                conn.close()

        threads = [
            threading.Thread(target=attempt_payment),
            threading.Thread(target=attempt_void),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)

        self.assertFalse(any(thread.is_alive() for thread in threads), "Concurrent payment/void workers did not finish cleanly.")
        self.voucher.refresh_from_db()
        self.assertLessEqual(self.voucher.valid_payment_total, self.voucher.amount_due)
        self.assertFalse(self.voucher.is_void and self.voucher.valid_payment_total > Decimal("0.00"))
        self.assertFalse((not self.voucher.is_void) and self.voucher.valid_payment_total > self.voucher.amount_due)


class PaymentDirectDatabaseGuardTests(TransactionTestCase):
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
            student_id="STU-PAY-DB-001",
            first_name="Ada",
            last_name="Guard",
            program=self.program,
            academic_session=self.session,
            admission_date="2026-09-01",
        )
        self.package = FeePackage.objects.create(
            name="Guard Package",
            program=self.program,
            academic_session=self.session,
        )
        self.component = FeeComponent.objects.create(name="Tuition", code="TUITION-DB")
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
            due_date="2026-10-20",
        )
        self.voucher = issue_voucher(
            installment_id=self.installment.pk,
            reference="REF-GUARD",
        )
        self.staff = User.objects.create_user(
            username="acct-admin-db",
            email="dbguard@example.com",
            password="Password123!",
            is_staff=True,
        )

    def test_database_trigger_rejects_direct_payment_mutation_and_deletion(self):
        payment = record_payment(
            voucher_id=self.voucher.pk,
            amount=Decimal("250.00"),
            payment_date="2026-10-12",
            reference="TXN-DB",
        )

        other_student = Student.objects.create(
            student_id="STU-PAY-DB-002",
            first_name="Grace",
            last_name="Other",
            program=self.program,
            academic_session=self.session,
            admission_date="2026-09-01",
        )
        other_package = FeePackage.objects.create(
            name="Guard Package 2",
            program=self.program,
            academic_session=self.session,
        )
        other_component = FeeComponent.objects.create(name="Tuition 2", code="TUITION-DB-2")
        FeePackageItem.objects.create(
            fee_package=other_package,
            fee_component=other_component,
            amount=Decimal("500.00"),
        )
        other_assignment = create_fee_assignment(
            student_id=other_student.pk,
            fee_package_id=other_package.pk,
        )
        other_installment = create_installment(
            student_fee_assignment_id=other_assignment.pk,
            installment_number=1,
            amount=Decimal("500.00"),
            voucher_issue_date="2026-10-11",
            due_date="2026-10-21",
        )
        other_voucher = issue_voucher(
            installment_id=other_installment.pk,
            reference="REF-OTHER",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE payments_payment SET amount = %s WHERE id = %s",
                        [Decimal("999.00"), payment.pk],
                    )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE payments_payment SET voucher_id = %s WHERE id = %s",
                        [other_voucher.pk, payment.pk],
                    )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE payments_payment SET is_void = TRUE, void_reason = %s, voided_at = NOW(), voided_by_id = %s WHERE id = %s",
                        ["Direct SQL void", self.staff.pk, payment.pk],
                    )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM payments_payment WHERE id = %s", [payment.pk])

    def test_database_trigger_rejects_voucher_void_when_valid_payments_exist(self):
        payment = record_payment(
            voucher_id=self.voucher.pk,
            amount=Decimal("250.00"),
            payment_date="2026-10-12",
            reference="TXN-DB-VOID",
        )
        self.assertEqual(payment.amount, Decimal("250.00"))

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('app.allow_voucher_void', 'on', true)")
                    sid = transaction.savepoint()
                    try:
                        cursor.execute(
                            "UPDATE fees_voucher SET is_void = TRUE, void_reason = %s, voided_at = NOW(), voided_by_id = %s, updated_at = NOW() WHERE id = %s",
                            ["Direct SQL void", self.staff.pk, self.voucher.pk],
                        )
                    except IntegrityError:
                        transaction.savepoint_rollback(sid)
                        raise
                    finally:
                        cursor.execute("SELECT set_config('app.allow_voucher_void', '', true)")

        self.voucher.refresh_from_db()
        self.assertFalse(self.voucher.is_void)

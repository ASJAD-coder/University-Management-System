"""Create a small, repeatable learning dataset using the normal financial services."""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from academic.models import AcademicSession, Semester, Department, Program
from audit.models import AuditLog
from students.models import Student
from fees.models import FeeComponent, FeePackage, FeePackageItem
from fees.services import create_fee_assignment, create_installment, issue_voucher
from payments.services import record_payment


class Command(BaseCommand):
    help = "Add labeled demo academics, six students, fee plans, vouchers and payments."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Validate the dataset, then roll it back.")

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo records can only be loaded with DJANGO_DEBUG=True.")
        # This named session is also the completion marker. All writes commit together.
        session, created = AcademicSession.objects.get_or_create(
            name="DEMO 2026-2030",
            defaults={"start_year": 2026, "end_year": 2030},
        )
        if not created:
            self.stdout.write("Demo dataset already exists; no records changed.")
            return
        if Student.objects.filter(student_id__startswith="DEMO-").exists():
            raise CommandError("Existing DEMO student IDs found; no records changed.")
        today = timezone.localdate()
        semester = Semester.objects.create(name="DEMO Semester 1", number=1, academic_session=session)
        Semester.objects.create(name="DEMO Semester 2", number=2, academic_session=session)
        components = []
        for code, name in [("TUITION", "Tuition"), ("ADMISSION", "Admission"), ("RESOURCES", "Learning resources")]:
            if FeeComponent.objects.filter(code=f"DEMO-{code}").exists():
                raise CommandError("Demo fee codes already exist; no records changed.")
            components.append(FeeComponent.objects.create(
                code=f"DEMO-{code}", name=f"DEMO {name}",
                description="Fictional fee component for learning and demonstrations.",
            ))
        students = [
            ("CS", "Computing", "BS Computer Science", (80000, 10000, 10000), [
                ("Ayesha", "Khan", "paid"), ("Ahmed", "Ali", "partial"), ("Sara", "Malik", "unpaid")]),
            ("BUS", "Business", "BBA Business Administration", (60000, 10000, 10000), [
                ("Hassan", "Raza", "paid"), ("Fatima", "Noor", "partial"), ("Bilal", "Ahmed", "unpaid")]),
        ]
        index = 0
        for code, department_name, program_name, amounts, examples in students:
            department = Department.objects.create(name=f"DEMO {department_name}", code=f"DEMO-{code}")
            program = Program.objects.create(name=f"DEMO {program_name}", code=f"DEMO-{code}", department=department, duration_years=4)
            package = FeePackage.objects.create(
                name=f"DEMO {code} First Semester", program=program, academic_session=session,
                description="Fictional first-semester fee package; amounts are demonstration values in PKR.",
            )
            for component, amount in zip(components, amounts):
                FeePackageItem.objects.create(fee_package=package, fee_component=component, amount=Decimal(amount))
            for first, last, scenario in examples:
                index += 1
                student = Student(
                    student_id=f"DEMO-{index:03d}", first_name=first, last_name=f"{last} (Demo)",
                    email=f"demo.student{index}@example.com", program=program, academic_session=session,
                    current_semester=semester, admission_date=today - timedelta(days=60),
                )
                student.full_clean()
                student.save()
                assignment = create_fee_assignment(
                    student_id=student.pk, fee_package_id=package.pk,
                    notes=f"DEMO learning example: {scenario}. Fictional student and finances.",
                )
                half = Decimal(sum(amounts)) / 2
                for number in (1, 2):
                    installment = create_installment(
                        student_fee_assignment_id=assignment.pk, installment_number=number, amount=half,
                        voucher_issue_date=today - timedelta(days=15),
                        due_date=today + timedelta(days=-5 if number == 1 else 30),
                        notes="DEMO: first installment due five days ago; second due in 30 days.",
                    )
                    voucher = issue_voucher(installment_id=installment.pk, reference=f"DEMO-{index:03d}-{number}")
                    if scenario == "paid" or (scenario == "partial" and number == 1):
                        record_payment(
                            voucher_id=voucher.pk, amount=half if scenario == "paid" else half / 2,
                            payment_date=today - timedelta(days=2), reference=f"DEMO-PAY-{index:03d}-{number}",
                            notes="Fictional demo payment; no real money received.",
                        )
                self.stdout.write(f"{student.student_id}: {first} {last} - {scenario}")
        AuditLog.objects.create(
            action=AuditLog.Action.CREATE, object_type="DemoDataset", object_id=str(session.pk),
            actor_username="seed_demo", summary="DEMO dataset: 6 fictional students, 2 packages, 12 vouchers and 6 payments.",
        )
        if options["dry_run"]:
            transaction.set_rollback(True)
            self.stdout.write(self.style.SUCCESS("Dry run passed; all demo records rolled back."))
        else:
            self.stdout.write(self.style.SUCCESS("Demo loaded: PKR 540,000 assigned; 225,000 paid; 315,000 outstanding."))

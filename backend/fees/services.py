from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import Sum
from django.utils import timezone

from students.models import Student

from .models import (
    FeeComponent,
    FeePackage,
    Installment,
    StudentFeeAssignment,
    StudentFeeAssignmentItem,
    Voucher,
)


def _constraint_name(error):
    cause = error.__cause__
    diagnostic = getattr(cause, "diag", None)
    return getattr(diagnostic, "constraint_name", None)


@transaction.atomic
def create_fee_assignment(
    *,
    student_id,
    fee_package_id,
    notes="",
    amount_overrides=None,
):
    amount_overrides = amount_overrides or {}
    try:
        student = Student.objects.select_for_update().get(pk=student_id)
    except Student.DoesNotExist as error:
        raise ValidationError({"student": "The selected student does not exist."}) from error

    try:
        fee_package = FeePackage.objects.select_for_update().get(
            pk=fee_package_id
        )
    except FeePackage.DoesNotExist as error:
        raise ValidationError(
            {"fee_package": "The selected fee package does not exist."}
        ) from error

    if not fee_package.is_active:
        raise ValidationError(
            {"fee_package": "An archived fee package cannot be assigned."}
        )
    if student.program_id != fee_package.program_id:
        raise ValidationError(
            {"fee_package": "The package program must match the student's program."}
        )
    if student.academic_session_id != fee_package.academic_session_id:
        raise ValidationError(
            {
                "fee_package": (
                    "The package academic session must match the student's "
                    "academic session."
                )
            }
        )

    package_items = list(
        fee_package.items.select_related("fee_component").order_by("pk")
    )
    if not package_items:
        raise ValidationError(
            {"fee_package": "A package must contain at least one fee component."}
        )
    locked_components = {
        component.pk: component
        for component in FeeComponent.objects.select_for_update()
        .filter(pk__in=[item.fee_component_id for item in package_items])
        .order_by("pk")
    }

    package_component_ids = {str(item.fee_component_id) for item in package_items}
    unexpected_overrides = set(amount_overrides) - package_component_ids
    if unexpected_overrides:
        raise ValidationError(
            {
                "amount_overrides": (
                    "Overrides may only reference components already in the package."
                )
            }
        )

    for component_id, override in amount_overrides.items():
        if (
            not isinstance(override, Decimal)
            or not override.is_finite()
            or override < 0
        ):
            raise ValidationError(
                {
                    "amount_overrides": (
                        f"Override for component {component_id} must be a "
                        "non-negative decimal amount."
                    )
                }
            )
        if override.as_tuple().exponent < -2 or override >= Decimal("10000000000"):
            raise ValidationError(
                {
                    "amount_overrides": (
                        f"Override for component {component_id} exceeds the "
                        "supported monetary precision."
                    )
                }
            )

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT current_setting('app.allow_fee_assignment_snapshot', true)"
                )
                previous_setting = cursor.fetchone()[0] or ""
                cursor.execute(
                    "SELECT set_config('app.allow_fee_assignment_snapshot', 'on', true)"
                )

            assignment = StudentFeeAssignment.objects.create(
                student=student,
                fee_package=fee_package,
                assigned_at=timezone.now(),
                notes=notes,
            )
            StudentFeeAssignmentItem.objects.bulk_create(
                [
                    StudentFeeAssignmentItem(
                        assignment=assignment,
                        fee_component=package_item.fee_component,
                        fee_component_name=locked_components[
                            package_item.fee_component_id
                        ].name,
                        fee_component_code=locked_components[
                            package_item.fee_component_id
                        ].code,
                        package_amount=package_item.amount,
                        amount=amount_overrides.get(
                            str(package_item.fee_component_id),
                            package_item.amount,
                        ),
                    )
                    for package_item in package_items
                ]
            )
            StudentFeeAssignment.objects.filter(pk=assignment.pk).update(
                snapshot_locked=True,
            )
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT set_config('app.allow_fee_assignment_snapshot', %s, true)",
                    [previous_setting],
                )
            assignment.snapshot_locked = True
            return assignment
    except IntegrityError as error:
        if _constraint_name(error) == "student_fee_assignment_active_unique":
            raise ValidationError(
                {
                    "fee_package": (
                        "This student already has an active assignment for this package."
                    )
                }
            ) from error
        raise


@transaction.atomic
def void_fee_assignment(*, assignment_id):
    try:
        assignment = StudentFeeAssignment.objects.select_for_update().get(
            pk=assignment_id
        )
    except StudentFeeAssignment.DoesNotExist as error:
        raise ValidationError(
            {"detail": "The selected fee assignment does not exist."}
        ) from error
    if Voucher.objects.filter(
        installment__student_fee_assignment=assignment,
        is_void=False,
    ).exists():
        raise ValidationError(
            {
                "detail": (
                    "This fee assignment has active vouchers. Cancel those vouchers first; "
                    "vouchers that already have payments cannot be cancelled."
                )
            }
        )
    assignment.void()
    return assignment


@transaction.atomic
def create_installment(
    *,
    student_fee_assignment_id,
    installment_number,
    amount,
    voucher_issue_date,
    due_date,
    notes="",
):
    try:
        assignment = StudentFeeAssignment.objects.select_for_update().get(
            pk=student_fee_assignment_id
        )
    except StudentFeeAssignment.DoesNotExist as error:
        raise ValidationError(
            {"student_fee_assignment": "The selected assignment does not exist."}
        ) from error

    if assignment.status != StudentFeeAssignment.Status.ACTIVE:
        raise ValidationError(
            {"student_fee_assignment": "Only active assignments can receive installments."}
        )

    installment = Installment(
        student_fee_assignment=assignment,
        installment_number=installment_number,
        amount=amount,
        voucher_issue_date=voucher_issue_date,
        due_date=due_date,
        notes=notes,
    )
    try:
        installment.full_clean()
    except ValidationError as error:
        raise error

    scheduled_total = assignment.installments.aggregate(
        total=Sum("amount")
    )["total"] or Decimal("0.00")
    if scheduled_total + amount > assignment.total_fee:
        raise ValidationError(
            {
                "amount": (
                    "This installment would exceed the remaining amount for "
                    "the student fee assignment."
                )
            }
        )

    try:
        installment.save()
        return installment
    except IntegrityError as error:
        constraint_name = _constraint_name(error)
        if constraint_name == "installment_assignment_number_unique":
            raise ValidationError(
                {
                    "installment_number": (
                        "This installment number already exists for the assignment."
                    )
                }
            ) from error
        if constraint_name in {
            "installment_number_positive",
            "installment_amount_positive",
            "installment_due_date_not_before_issue",
        }:
            raise ValidationError(
                {"detail": "The installment violates a database validation rule."}
            ) from error
        if constraint_name in {
            "installment_assignment_active_required",
            "installment_total_not_exceeded",
            "installment_immutable",
        }:
            raise ValidationError(
                {"detail": "The installment violates an assignment schedule rule."}
            ) from error
        raise


@transaction.atomic
def issue_voucher(*, installment_id, reference=""):
    try:
        installment = (
            Installment.objects.select_for_update()
            .select_related("student_fee_assignment", "student_fee_assignment__student")
            .get(pk=installment_id)
        )
    except Installment.DoesNotExist as error:
        raise ValidationError(
            {"installment": "The selected installment does not exist."}
        ) from error

    assignment = StudentFeeAssignment.objects.select_for_update().get(
        pk=installment.student_fee_assignment_id
    )
    if assignment.status != StudentFeeAssignment.Status.ACTIVE:
        raise ValidationError(
            {"installment": "Installments on voided assignments cannot be invoiced."}
        )
    if Voucher.objects.filter(installment=installment, is_void=False).exists():
        raise ValidationError(
            {"installment": "This installment already has an active voucher."}
        )

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM pg_class
                WHERE relname = 'fees_voucher_number_seq'
                  AND relkind = 'S'
            )
            """
        )
        sequence_exists = cursor.fetchone()[0]
        if not sequence_exists:
            cursor.execute("CREATE SEQUENCE IF NOT EXISTS fees_voucher_number_seq")
        cursor.execute("SELECT nextval('fees_voucher_number_seq')")
        sequence_value = cursor.fetchone()[0]
        cursor.execute(
            "SELECT set_config('app.allow_voucher_issue', 'on', true)"
        )

    voucher = Voucher(
        voucher_number=f"V-{sequence_value:08d}",
        installment=installment,
        student=assignment.student,
        amount_due=installment.amount,
        issue_date=installment.voucher_issue_date,
        due_date=installment.due_date,
        reference=reference,
    )
    try:
        try:
            with transaction.atomic():
                voucher.save()
        except IntegrityError as error:
            diagnostic = getattr(error.__cause__, "diag", None)
            constraint_name = getattr(diagnostic, "constraint_name", None)
            if constraint_name == "voucher_active_unique_per_installment":
                raise ValidationError(
                    {"installment": "This installment already has an active voucher."}
                ) from error
            raise
    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('app.allow_voucher_issue', '', true)"
            )
    return voucher


@transaction.atomic
def void_voucher(*, voucher_id, void_reason, voided_by):
    try:
        voucher = Voucher.objects.select_for_update().get(pk=voucher_id)
    except Voucher.DoesNotExist as error:
        raise ValidationError({"detail": "The selected voucher does not exist."}) from error

    reason = (void_reason or "").strip()
    if not reason:
        raise ValidationError({"void_reason": "A reason is required to void a voucher."})
    if voucher.is_void:
        raise ValidationError({"detail": "This voucher has already been voided."})

    from payments.models import Payment

    if Payment.objects.filter(voucher_id=voucher.pk, is_void=False).exists():
        raise ValidationError(
            {"detail": "A voucher with valid payments cannot be voided."}
        )

    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.allow_voucher_void', 'on', true)")
    Voucher.objects.filter(pk=voucher.pk).update(
        is_void=True,
        void_reason=reason,
        voided_at=timezone.now(),
        voided_by=voided_by,
        updated_at=timezone.now(),
    )
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.allow_voucher_void', '', true)")
    voucher.refresh_from_db()
    return voucher

from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db.models import (
    Count,
    DecimalField,
    F,
    OuterRef,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from fees.models import StudentFeeAssignment, Voucher
from payments.models import Payment
from students.models import Student

REPORTING_TIME_ZONE = ZoneInfo("Asia/Karachi")
MONEY_FIELD = DecimalField(max_digits=16, decimal_places=2)
ZERO_MONEY = Value(Decimal("0.00"), output_field=MONEY_FIELD)


def _date_range(datestart, dateend):
    filters = {}
    if datestart:
        filters["gte"] = timezone.make_aware(
            datetime.combine(datestart, time.min),
            REPORTING_TIME_ZONE,
        )
    if dateend:
        exclusive_end = dateend + timedelta(days=1)
        filters["lt"] = timezone.make_aware(
            datetime.combine(exclusive_end, time.min),
            REPORTING_TIME_ZONE,
        )
    return filters


def _filtered_records(params):
    assignments = StudentFeeAssignment.objects.filter(
        status=StudentFeeAssignment.Status.ACTIVE,
    )
    vouchers = Voucher.objects.filter(
        is_void=False,
        installment__student_fee_assignment__status=StudentFeeAssignment.Status.ACTIVE,
    )
    payments = Payment.objects.filter(
        is_void=False,
        voucher__is_void=False,
        voucher__installment__student_fee_assignment__status=(
            StudentFeeAssignment.Status.ACTIVE
        ),
    )

    if params.get("academic_session"):
        session_id = params["academic_session"]
        assignments = assignments.filter(
            fee_package__academic_session_id=session_id,
        )
        vouchers = vouchers.filter(
            installment__student_fee_assignment__fee_package__academic_session_id=session_id,
        )
        payments = payments.filter(
            voucher__installment__student_fee_assignment__fee_package__academic_session_id=session_id,
        )
    if params.get("semester"):
        semester_id = params["semester"]
        assignments = assignments.filter(student__current_semester_id=semester_id)
        vouchers = vouchers.filter(
            installment__student_fee_assignment__student__current_semester_id=semester_id,
        )
        payments = payments.filter(
            voucher__installment__student_fee_assignment__student__current_semester_id=semester_id,
        )
    if params.get("student"):
        student_id = params["student"]
        assignments = assignments.filter(student_id=student_id)
        vouchers = vouchers.filter(
            installment__student_fee_assignment__student_id=student_id,
        )
        payments = payments.filter(
            voucher__installment__student_fee_assignment__student_id=student_id,
        )

    date_filters = _date_range(params.get("date_from"), params.get("date_to"))
    if date_filters:
        assignments = assignments.filter(
            **{f"assigned_at__{lookup}": value for lookup, value in date_filters.items()}
        )
        vouchers = vouchers.filter(
            **{f"issue_date__{lookup}": value.date() for lookup, value in date_filters.items()}
        )
        payments = payments.filter(
            **{f"payment_date__{lookup}": value.date() for lookup, value in date_filters.items()}
        )
    return assignments, vouchers, payments


def _payment_totals_by_voucher():
    return (
        Payment.objects.filter(voucher_id=OuterRef("pk"), is_void=False)
        .values("voucher_id")
        .annotate(total=Sum("amount"))
        .values("total")[:1]
    )


def _outstanding_vouchers(vouchers):
    return (
        vouchers.annotate(
            report_valid_paid=Coalesce(
                Subquery(_payment_totals_by_voucher(), output_field=MONEY_FIELD),
                ZERO_MONEY,
            ),
        )
        .annotate(
            report_outstanding=Greatest(
                F("amount_due") - F("report_valid_paid"),
                ZERO_MONEY,
            ),
        )
        .filter(report_outstanding__gt=Decimal("0.00"))
    )


def _decimal(value):
    return format(value or Decimal("0.00"), ".2f")


def _scalar_total(queryset, field):
    return queryset.aggregate(total=Sum(field))["total"] or Decimal("0.00")


def _grouped_metric(queryset, paths, expression):
    return queryset.values(
        group_id=F(paths["id"]),
        group_name=F(paths["name"]),
        session_id=F(paths["session_id"]),
        session_name=F(paths["session_name"]),
    ).annotate(total=Sum(expression))


def _grouped_financials(
    assignments,
    vouchers,
    payments,
    dimension,
    outstanding_vouchers=None,
):
    if dimension == "session":
        paths = {
            "id": "fee_package__academic_session__id",
            "name": "fee_package__academic_session__name",
            "session_id": "fee_package__academic_session__id",
            "session_name": "fee_package__academic_session__name",
        }
        voucher_prefix = "installment__student_fee_assignment__fee_package__academic_session"
        payment_prefix = "voucher__installment__student_fee_assignment__fee_package__academic_session"
    else:
        paths = {
            "id": "student__current_semester_id",
            "name": "student__current_semester__name",
            "session_id": "student__current_semester__academic_session_id",
            "session_name": "student__current_semester__academic_session__name",
        }
        voucher_prefix = "installment__student_fee_assignment__student__current_semester"
        payment_prefix = "voucher__installment__student_fee_assignment__student__current_semester"

    assigned = _grouped_metric(
        assignments,
        paths,
        "items__amount",
    )
    voucher_paths = {
        "id": f"{voucher_prefix}__id",
        "name": f"{voucher_prefix}__name",
        "session_id": (
            f"{voucher_prefix}__id"
            if dimension == "session"
            else f"{voucher_prefix}__academic_session__id"
        ),
        "session_name": (
            f"{voucher_prefix}__name"
            if dimension == "session"
            else f"{voucher_prefix}__academic_session__name"
        ),
    }
    issued = _grouped_metric(vouchers, voucher_paths, "amount_due")
    payment_paths = {
        "id": f"{payment_prefix}__id",
        "name": f"{payment_prefix}__name",
        "session_id": (
            f"{payment_prefix}__id"
            if dimension == "session"
            else f"{payment_prefix}__academic_session__id"
        ),
        "session_name": (
            f"{payment_prefix}__name"
            if dimension == "session"
            else f"{payment_prefix}__academic_session__name"
        ),
    }
    collected = _grouped_metric(payments, payment_paths, "amount")

    outstanding_paths = {
        "id": f"{voucher_prefix}__id",
        "name": f"{voucher_prefix}__name",
        "session_id": (
            f"{voucher_prefix}__id"
            if dimension == "session"
            else f"{voucher_prefix}__academic_session__id"
        ),
        "session_name": (
            f"{voucher_prefix}__name"
            if dimension == "session"
            else f"{voucher_prefix}__academic_session__name"
        ),
    }
    outstanding_source = vouchers if outstanding_vouchers is None else outstanding_vouchers
    outstanding = _grouped_metric(
        _outstanding_vouchers(outstanding_source),
        outstanding_paths,
        F("report_outstanding"),
    )

    buckets = {}
    for metric, rows in (
        ("assigned_fee_total", assigned),
        ("voucher_amount_total", issued),
        ("payments_collected_total", collected),
        ("outstanding_voucher_balance", outstanding),
    ):
        for row in rows:
            key = row["group_id"]
            bucket = buckets.setdefault(
                key,
                {
                    "id": key,
                    "name": row["group_name"] or (
                        "No current semester assigned"
                        if dimension == "semester"
                        else "Unknown academic session"
                    ),
                    "academic_session_id": row["session_id"],
                    "academic_session": row["session_name"],
                    "assigned_fee_total": Decimal("0.00"),
                    "voucher_amount_total": Decimal("0.00"),
                    "payments_collected_total": Decimal("0.00"),
                    "outstanding_voucher_balance": Decimal("0.00"),
                },
            )
            bucket[metric] = row["total"] or Decimal("0.00")

    return [
        {
            **bucket,
            "assigned_fee_total": _decimal(bucket["assigned_fee_total"]),
            "voucher_amount_total": _decimal(bucket["voucher_amount_total"]),
            "payments_collected_total": _decimal(bucket["payments_collected_total"]),
            "outstanding_voucher_balance": _decimal(bucket["outstanding_voucher_balance"]),
        }
        for bucket in sorted(
            buckets.values(),
            key=lambda row: (
                row["academic_session"] or "",
                row["name"] or "",
            ),
        )
    ]


def _monthly_collections(payments):
    rows = (
        payments.values("payment_date__year", "payment_date__month")
        .annotate(total=Sum("amount"), payment_count=Count("pk"))
        .order_by("payment_date__year", "payment_date__month")
    )
    return [
        {
            "month": f"{row['payment_date__year']:04d}-{row['payment_date__month']:02d}",
            "total": _decimal(row["total"]),
            "payment_count": row["payment_count"],
        }
        for row in rows
    ]


def _outstanding_records(vouchers):
    rows = _outstanding_vouchers(vouchers).select_related(
        "student",
        "student__current_semester",
        "installment",
        "installment__student_fee_assignment",
        "installment__student_fee_assignment__fee_package",
        "installment__student_fee_assignment__fee_package__academic_session",
    ).order_by("due_date", "pk")
    return [
        {
            "voucher_id": row.pk,
            "voucher_number": row.voucher_number,
            "student_id": row.student.student_id,
            "student_name": f"{row.student.first_name} {row.student.last_name}".strip(),
            "academic_session_id": (
                row.installment.student_fee_assignment.fee_package.academic_session_id
            ),
            "academic_session": (
                row.installment.student_fee_assignment.fee_package.academic_session.name
            ),
            "semester_id": row.student.current_semester_id,
            "semester": (
                row.student.current_semester.name
                if row.student.current_semester_id
                else None
            ),
            "voucher_amount": _decimal(row.amount_due),
            "valid_payments_received": _decimal(row.report_valid_paid),
            "outstanding_balance": _decimal(row.report_outstanding),
            "issue_date": row.issue_date.isoformat(),
            "due_date": row.due_date.isoformat(),
        }
        for row in rows
    ]


def _history_records(student, params):
    assignments = StudentFeeAssignment.objects.filter(student_id=student.pk).select_related(
        "fee_package",
        "fee_package__academic_session",
        "fee_package__program",
    ).prefetch_related("items")
    vouchers = Voucher.objects.filter(
        installment__student_fee_assignment__student_id=student.pk,
    )
    payments = Payment.objects.filter(
        voucher__installment__student_fee_assignment__student_id=student.pk,
    ).select_related("voucher")

    if params.get("academic_session"):
        session_id = params["academic_session"]
        assignments = assignments.filter(
            fee_package__academic_session_id=session_id,
        )
        vouchers = vouchers.filter(
            installment__student_fee_assignment__fee_package__academic_session_id=session_id,
        )
        payments = payments.filter(
            voucher__installment__student_fee_assignment__fee_package__academic_session_id=session_id,
        )
    if params.get("semester"):
        semester_id = params["semester"]
        assignments = assignments.filter(student__current_semester_id=semester_id)
        vouchers = vouchers.filter(
            installment__student_fee_assignment__student__current_semester_id=semester_id,
        )
        payments = payments.filter(
            voucher__installment__student_fee_assignment__student__current_semester_id=semester_id,
        )

    date_filters = _date_range(params.get("date_from"), params.get("date_to"))
    if date_filters:
        assignments = assignments.filter(
            **{f"assigned_at__{lookup}": value for lookup, value in date_filters.items()}
        )
        vouchers = vouchers.filter(
            **{f"issue_date__{lookup}": value.date() for lookup, value in date_filters.items()}
        )
        payments = payments.filter(
            **{f"payment_date__{lookup}": value.date() for lookup, value in date_filters.items()}
        )
    return assignments, vouchers, payments


def financial_report(params):
    assignments, vouchers, payments = _filtered_records(params)
    _, current_vouchers, _ = _filtered_records(
        {**params, "date_from": None, "date_to": None}
    )
    outstanding = _outstanding_vouchers(current_vouchers)
    active_assignment_count = assignments.values("pk").distinct().count()
    active_voucher_count = vouchers.count()
    valid_payment_count = payments.count()

    assigned_total = _scalar_total(assignments, "items__amount")
    voucher_total = _scalar_total(vouchers, "amount_due")
    collected_total = _scalar_total(payments, "amount")
    outstanding_total = _scalar_total(outstanding, "report_outstanding")

    return {
        "metadata": {
            "reporting_timezone": "Asia/Karachi",
            "date_range": {
                "date_from": params.get("date_from").isoformat() if params.get("date_from") else None,
                "date_to": params.get("date_to").isoformat() if params.get("date_to") else None,
                "assignment_date": "assigned_at converted to Asia/Karachi local date",
                "voucher_date": "voucher issue_date",
                "collection_date": "payment_date",
                "outstanding_date": "Current balance for active vouchers; date range does not apply to this as-of-now metric.",
            },
            "semester_attribution": (
                "Current student.current_semester at report time; historical payments "
                "are not permanently attributed to a semester in the schema."
            ),
            "definitions": {
                "assigned_fee_total": "Snapshot item amounts for active student fee assignments.",
                "voucher_amount_total": "amount_due for non-void vouchers on active assignments.",
                "payments_collected_total": "Amounts of non-void payments on non-void vouchers and active assignments.",
                "outstanding_voucher_balance": "Active voucher amount_due less valid non-void payments; unissued installments are excluded.",
            },
        },
        "summary": {
            "assigned_fee_total": _decimal(assigned_total),
            "voucher_amount_total": _decimal(voucher_total),
            "payments_collected_total": _decimal(collected_total),
            "outstanding_voucher_balance": _decimal(outstanding_total),
            "active_assignment_count": active_assignment_count,
            "active_voucher_count": active_voucher_count,
            "valid_payment_count": valid_payment_count,
        },
        "monthly_collections": _monthly_collections(payments),
        "semester_financials": _grouped_financials(
            assignments,
            vouchers,
            payments,
            "semester",
            current_vouchers,
        ),
        "academic_session_financials": _grouped_financials(
            assignments,
            vouchers,
            payments,
            "session",
            current_vouchers,
        ),
        "outstanding_records": _outstanding_records(current_vouchers),
    }


def student_financial_history(student_id, params):
    student = Student.objects.select_related(
        "program",
        "academic_session",
        "current_semester",
    ).get(pk=student_id)
    student_params = {**params, "student": student.pk}
    assignments, vouchers, payments = _filtered_records(student_params)
    _, current_vouchers, _ = _filtered_records(
        {**student_params, "date_from": None, "date_to": None}
    )
    all_assignments, all_vouchers, all_payments = _history_records(student, params)
    assignment_history = []
    for assignment in all_assignments:
        items = list(assignment.items.all())
        assignment_history.append(
            {
                "assignment_id": assignment.pk,
                "package": assignment.fee_package.name,
                "program": assignment.fee_package.program.name,
                "academic_session": assignment.fee_package.academic_session.name,
                "assigned_at": timezone.localtime(
                    assignment.assigned_at,
                    REPORTING_TIME_ZONE,
                ).isoformat(),
                "status": assignment.status,
                "snapshot_total": _decimal(
                    sum((item.amount for item in items), Decimal("0.00"))
                ),
                "items": [
                    {
                        "component_name": item.fee_component_name,
                        "component_code": item.fee_component_code,
                        "package_amount": _decimal(item.package_amount),
                        "assigned_amount": _decimal(item.amount),
                    }
                    for item in items
                ],
            }
        )

    voucher_history = []
    all_vouchers = all_vouchers.select_related(
        "installment",
        "installment__student_fee_assignment",
        "installment__student_fee_assignment__fee_package",
    ).annotate(
        report_valid_paid=Coalesce(
            Subquery(_payment_totals_by_voucher(), output_field=MONEY_FIELD),
            ZERO_MONEY,
        ),
    )
    for voucher in all_vouchers:
        voucher_history.append(
            {
                "voucher_id": voucher.pk,
                "voucher_number": voucher.voucher_number,
                "package": voucher.installment.student_fee_assignment.fee_package.name,
                "amount_due": _decimal(voucher.amount_due),
                "valid_payments_received": _decimal(
                    voucher.report_valid_paid
                    if voucher.installment.student_fee_assignment.status
                    == StudentFeeAssignment.Status.ACTIVE
                    else Decimal("0.00")
                ),
                "assignment_status": voucher.installment.student_fee_assignment.status,
                "status": voucher.status,
                "issue_date": voucher.issue_date.isoformat(),
                "due_date": voucher.due_date.isoformat(),
            }
        )

    payment_history = [
        {
            "payment_id": payment.pk,
            "voucher_number": payment.voucher.voucher_number,
            "amount": _decimal(payment.amount),
            "payment_date": payment.payment_date.isoformat(),
            "reference": payment.reference,
            "status": "VOIDED" if payment.is_void else "ACTIVE",
            "void_reason": payment.void_reason,
        }
        for payment in all_payments.order_by("payment_date", "pk")
    ]

    return {
        "student": {
            "id": student.pk,
            "student_id": student.student_id,
            "name": f"{student.first_name} {student.last_name}".strip(),
            "program": student.program.name,
            "academic_session": student.academic_session.name,
            "current_semester": (
                student.current_semester.name if student.current_semester_id else None
            ),
        },
        "summary": {
            "assigned_fee_total": _decimal(_scalar_total(assignments, "items__amount")),
            "voucher_amount_total": _decimal(_scalar_total(vouchers, "amount_due")),
            "payments_collected_total": _decimal(_scalar_total(payments, "amount")),
            "outstanding_voucher_balance": _decimal(
                _scalar_total(
                    _outstanding_vouchers(current_vouchers),
                    "report_outstanding",
                )
            ),
        },
        "assignments": assignment_history,
        "vouchers": voucher_history,
        "payments": payment_history,
    }

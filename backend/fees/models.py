from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinLengthValidator
from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone

from academic.models import AcademicSession, Program


class FeeComponent(models.Model):
    name = models.CharField(max_length=150, validators=[MinLengthValidator(1)])
    code = models.CharField(max_length=30)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "code"]
        constraints = [
            models.UniqueConstraint(fields=["code"], name="fee_component_code_unique"),
            models.CheckConstraint(condition=~Q(name=""), name="fee_component_name_not_empty"),
            models.CheckConstraint(condition=~Q(code=""), name="fee_component_code_not_empty"),
        ]

    def clean(self):
        super().clean()
        if self.name is not None:
            self.name = self.name.strip()
            if not self.name:
                raise ValidationError({"name": "Name cannot be blank."})
        if self.code is not None:
            self.code = self.code.strip().upper()
            if not self.code:
                raise ValidationError({"code": "Code cannot be blank."})

    def save(self, *args, **kwargs):
        if self.name is not None:
            self.name = self.name.strip()
        if self.code is not None:
            self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.code})"


class FeePackage(models.Model):
    name = models.CharField(max_length=150, validators=[MinLengthValidator(1)])
    program = models.ForeignKey(
        Program,
        on_delete=models.PROTECT,
        related_name="fee_packages",
    )
    academic_session = models.ForeignKey(
        AcademicSession,
        on_delete=models.PROTECT,
        related_name="fee_packages",
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["academic_session__start_year", "program__name", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["program", "academic_session", "name"],
                name="fee_package_name_unique_per_program_session",
                condition=Q(is_active=True),
            ),
            models.CheckConstraint(
                condition=~Q(name=""),
                name="fee_package_name_not_empty",
            ),
        ]

    def clean(self):
        super().clean()
        if self.name is not None:
            self.name = self.name.strip()
            if not self.name:
                raise ValidationError({"name": "Name cannot be blank."})

    def save(self, *args, **kwargs):
        if self.pk is not None:
            previous_active = FeePackage.objects.filter(pk=self.pk).values_list(
                "is_active",
                flat=True,
            ).first()
            if previous_active is False:
                raise ValidationError(
                    "Archived fee packages cannot be changed or reactivated."
                )
        if self.name is not None:
            self.name = self.name.strip()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError(
            "Fee packages cannot be deleted; deactivate them to preserve history."
        )

    def __str__(self):
        return f"{self.name} - {self.program} ({self.academic_session})"


class FeePackageItem(models.Model):
    fee_package = models.ForeignKey(
        FeePackage,
        on_delete=models.PROTECT,
        related_name="items",
    )
    fee_component = models.ForeignKey(
        FeeComponent,
        on_delete=models.PROTECT,
        related_name="package_items",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["fee_package", "fee_component__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["fee_package", "fee_component"],
                name="fee_package_component_unique",
            ),
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="fee_package_item_amount_nonnegative",
            ),
        ]

    def clean(self):
        super().clean()
        if self.fee_package_id is not None and not FeePackage.objects.filter(
            pk=self.fee_package_id,
            is_active=True,
        ).exists():
            raise ValidationError(
                {"fee_package": "Items cannot be changed on an archived package."}
            )
        if self.amount is not None and self.amount < 0:
            raise ValidationError({"amount": "Amount must be greater than or equal to zero."})

    def save(self, *args, **kwargs):
        if self.pk is not None:
            previous_package_id = FeePackageItem.objects.filter(
                pk=self.pk
            ).values_list("fee_package_id", flat=True).first()
            if previous_package_id is not None and previous_package_id != self.fee_package_id:
                raise ValidationError(
                    {"fee_package": "An item cannot be moved to a different package."}
                )
        if not FeePackage.objects.filter(
            pk=self.fee_package_id,
            is_active=True,
        ).exists():
            raise ValidationError(
                {"fee_package": "Items cannot be changed on an archived package."}
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if not FeePackage.objects.filter(
            pk=self.fee_package_id,
            is_active=True,
        ).exists():
            raise ValidationError(
                "Items cannot be deleted from an archived fee package."
            )
        super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.fee_component} - {self.amount}"


class StudentFeeAssignment(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        VOIDED = "VOIDED", "Voided"

    student = models.ForeignKey(
        "students.Student",
        on_delete=models.PROTECT,
        related_name="fee_assignments",
    )
    fee_package = models.ForeignKey(
        FeePackage,
        on_delete=models.PROTECT,
        related_name="student_assignments",
    )
    assigned_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    notes = models.TextField(blank=True)
    snapshot_locked = models.BooleanField(default=False, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-assigned_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["ACTIVE", "VOIDED"]),
                name="student_fee_assignment_status_valid",
            ),
            models.UniqueConstraint(
                fields=["student", "fee_package"],
                condition=Q(status="ACTIVE"),
                name="student_fee_assignment_active_unique",
            ),
        ]
        indexes = [
            models.Index(
                fields=["student", "status"],
                name="fee_assign_student_status_idx",
            ),
            models.Index(
                fields=["fee_package", "status"],
                name="fee_assign_package_status_idx",
            ),
        ]

    def clean(self):
        super().clean()
        if self.student_id and self.fee_package_id:
            student = self.student
            fee_package = self.fee_package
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

    @property
    def total_fee(self):
        cached_total = self.__dict__.get("total_fee")
        if cached_total is not None:
            return cached_total
        prefetched_items = getattr(self, "_prefetched_objects_cache", {}).get("items")
        if prefetched_items is not None:
            return sum((item.amount for item in prefetched_items), start=0)
        return self.items.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    def save(self, *args, **kwargs):
        if self.pk is not None:
            previous = StudentFeeAssignment.objects.filter(pk=self.pk).values(
                "student_id",
                "fee_package_id",
                "assigned_at",
                "status",
                "snapshot_locked",
            ).first()
            if previous is not None:
                if (
                    previous["student_id"] != self.student_id
                    or previous["fee_package_id"] != self.fee_package_id
                    or previous["assigned_at"] != self.assigned_at
                    or previous["snapshot_locked"] and not self.snapshot_locked
                    or previous["status"] == self.Status.VOIDED
                    and self.status != self.Status.VOIDED
                    or previous["status"] == self.Status.ACTIVE
                    and self.status not in (self.Status.ACTIVE, self.Status.VOIDED)
                ):
                    raise ValidationError(
                        "Assignment financial references and lifecycle cannot be changed."
                    )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Fee assignments are historical records and cannot be deleted.")

    def void(self):
        if self.status == self.Status.VOIDED:
            raise ValidationError({"status": "This assignment is already voided."})
        self.status = self.Status.VOIDED
        self.save(update_fields=["status", "updated_at"])

    def __str__(self):
        return f"{self.student.student_id} - {self.fee_package}"


class StudentFeeAssignmentItem(models.Model):
    assignment = models.ForeignKey(
        StudentFeeAssignment,
        on_delete=models.PROTECT,
        related_name="items",
    )
    fee_component = models.ForeignKey(
        FeeComponent,
        on_delete=models.PROTECT,
        related_name="assignment_items",
    )
    fee_component_name = models.CharField(max_length=150)
    fee_component_code = models.CharField(max_length=30)
    package_amount = models.DecimalField(max_digits=12, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["fee_component_name", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["assignment", "fee_component"],
                name="student_fee_assignment_component_unique",
            ),
            models.CheckConstraint(
                condition=Q(package_amount__gte=0),
                name="student_fee_package_amount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="student_fee_amount_nonnegative",
            ),
        ]

    def clean(self):
        super().clean()
        if self.amount is not None and self.amount < 0:
            raise ValidationError({"amount": "Amount must be greater than or equal to zero."})
        if self.package_amount is not None and self.package_amount < 0:
            raise ValidationError(
                {"package_amount": "Package amount must be greater than or equal to zero."}
            )

    def save(self, *args, **kwargs):
        raise ValidationError(
            "Assignment items are created from a fee package and cannot be edited directly."
        )

    def delete(self, *args, **kwargs):
        raise ValidationError("Assignment items are historical and cannot be deleted.")

    def __str__(self):
        return f"{self.fee_component_name} - {self.amount}"


class Installment(models.Model):
    student_fee_assignment = models.ForeignKey(
        StudentFeeAssignment,
        on_delete=models.PROTECT,
        related_name="installments",
    )
    installment_number = models.PositiveIntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    voucher_issue_date = models.DateField()
    due_date = models.DateField()
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["student_fee_assignment", "installment_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["student_fee_assignment", "installment_number"],
                name="installment_assignment_number_unique",
            ),
            models.CheckConstraint(
                condition=Q(installment_number__gt=0),
                name="installment_number_positive",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="installment_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(due_date__gte=models.F("voucher_issue_date")),
                name="installment_due_date_not_before_issue",
            ),
        ]
        indexes = [
            models.Index(
                fields=["voucher_issue_date"],
                name="installment_issue_date_idx",
            ),
            models.Index(fields=["due_date"], name="installment_due_date_idx"),
        ]

    def clean(self):
        super().clean()
        if self.installment_number is not None and self.installment_number < 1:
            raise ValidationError(
                {"installment_number": "Installment number must be positive."}
            )
        if self.amount is not None and self.amount <= 0:
            raise ValidationError({"amount": "Amount must be greater than zero."})
        if (
            self.voucher_issue_date is not None
            and self.due_date is not None
            and self.due_date < self.voucher_issue_date
        ):
            raise ValidationError(
                {"due_date": "Due date cannot be earlier than voucher issue date."}
            )

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("Installments are append-only and cannot be edited.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Installments are historical schedule records and cannot be deleted.")

    def __str__(self):
        return (
            f"Assignment {self.student_fee_assignment_id} "
            f"- Installment {self.installment_number}"
        )


class Voucher(models.Model):
    voucher_number = models.CharField(max_length=24, unique=True)
    installment = models.ForeignKey(
        Installment,
        on_delete=models.PROTECT,
        related_name="vouchers",
    )
    student = models.ForeignKey(
        "students.Student",
        on_delete=models.PROTECT,
        related_name="vouchers",
    )
    amount_due = models.DecimalField(max_digits=12, decimal_places=2)
    issue_date = models.DateField()
    due_date = models.DateField()
    reference = models.CharField(max_length=100, blank=True)
    is_void = models.BooleanField(default=False)
    void_reason = models.TextField(blank=True)
    voided_at = models.DateTimeField(blank=True, null=True)
    voided_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="voided_vouchers",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["installment"],
                condition=Q(is_void=False),
                name="voucher_active_unique_per_installment",
            ),
            models.CheckConstraint(
                condition=Q(amount_due__gt=0),
                name="voucher_amount_due_positive",
            ),
            models.CheckConstraint(
                condition=Q(due_date__gte=models.F("issue_date")),
                name="voucher_due_date_not_before_issue",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        is_void=True,
                        void_reason__gt="",
                        voided_at__isnull=False,
                        voided_by__isnull=False,
                    )
                    | Q(
                        is_void=False,
                        void_reason="",
                        voided_at__isnull=True,
                        voided_by__isnull=True,
                    )
                ),
                name="voucher_void_state_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["issue_date"], name="voucher_issue_date_idx"),
            models.Index(fields=["due_date"], name="voucher_due_date_idx"),
        ]

    def clean(self):
        super().clean()
        if self.amount_due is not None and self.amount_due <= 0:
            raise ValidationError({"amount_due": "Amount due must be greater than zero."})
        if (
            self.issue_date is not None
            and self.due_date is not None
            and self.due_date < self.issue_date
        ):
            raise ValidationError(
                {"due_date": "Due date cannot be earlier than issue date."}
            )
        if self.is_void:
            if not self.void_reason.strip() or not self.voided_at or not self.voided_by_id:
                raise ValidationError(
                    {"void_reason": "A voided voucher requires reason, timestamp, and user."}
                )
        elif self.void_reason or self.voided_at or self.voided_by_id:
            raise ValidationError(
                {"is_void": "An active voucher cannot have void details."}
            )

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("Voucher records are immutable; void them instead.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Voucher records are historical and cannot be deleted.")

    @property
    def status(self):
        return "VOIDED" if self.is_void else "ACTIVE"

    @property
    def valid_payment_total(self):
        return (
            self.payments.filter(is_void=False).aggregate(total=Sum("amount"))["total"]
            or Decimal("0.00")
        )

    @property
    def remaining_balance(self):
        return max(self.amount_due - self.valid_payment_total, Decimal("0.00"))

    @property
    def payment_status(self):
        total = self.valid_payment_total
        if total == 0:
            return "UNPAID"
        if total < self.amount_due:
            return "PARTIALLY_PAID"
        if total == self.amount_due:
            return "PAID"
        return "OVERPAID"

    def __str__(self):
        return self.voucher_number

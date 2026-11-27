from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone


class Payment(models.Model):
    voucher = models.ForeignKey(
        "fees.Voucher",
        on_delete=models.PROTECT,
        related_name="payments",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_date = models.DateField()
    reference = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    is_void = models.BooleanField(default=False)
    void_reason = models.TextField(blank=True)
    voided_at = models.DateTimeField(blank=True, null=True)
    voided_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="voided_payments",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-payment_date", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payment_amount_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(is_void=True, void_reason__gt="", voided_at__isnull=False, voided_by__isnull=False)
                    | Q(is_void=False, void_reason="", voided_at__isnull=True, voided_by__isnull=True)
                ),
                name="payment_void_state_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["voucher", "is_void"], name="payment_voucher_valid_idx"),
            models.Index(fields=["payment_date"], name="payment_date_idx"),
        ]

    def clean(self):
        super().clean()
        if self.amount is not None and self.amount <= 0:
            raise ValidationError({"amount": "Amount must be greater than zero."})
        if self.is_void:
            if not self.void_reason.strip() or self.voided_at is None or self.voided_by_id is None:
                raise ValidationError(
                    {"void_reason": "A voided payment requires reason, timestamp, and user."}
                )
        elif self.void_reason or self.voided_at or self.voided_by_id:
            raise ValidationError(
                {"is_void": "An active payment cannot have void details."}
            )
        if self.voucher_id is not None and getattr(self.voucher, "is_void", False):
            raise ValidationError({"voucher": "Payments cannot be recorded against a voided voucher."})

    def save(self, *args, **kwargs):
        if self.pk is not None:
            previous = Payment.objects.filter(pk=self.pk).values(
                "voucher_id",
                "amount",
                "payment_date",
                "reference",
                "notes",
                "is_void",
                "void_reason",
                "voided_at",
                "voided_by_id",
                "created_at",
            ).first()
            if previous is not None:
                immutable_fields = {
                    "voucher_id": self.voucher_id,
                    "amount": self.amount,
                    "payment_date": self.payment_date,
                    "reference": self.reference,
                    "notes": self.notes,
                    "created_at": self.created_at,
                }
                if any(previous.get(key) != value for key, value in immutable_fields.items()):
                    raise ValidationError(
                        "Payment financial identity cannot be changed after creation."
                    )
                if previous["is_void"] is True and self.is_void is not True:
                    raise ValidationError("A voided payment cannot be reactivated.")
                if previous["is_void"] is False and self.is_void is True:
                    if not self.void_reason.strip():
                        raise ValidationError({"void_reason": "A meaningful void reason is required."})
                    if self.voided_at is None or self.voided_by_id is None:
                        raise ValidationError(
                            {"voided_by": "Voiding requires a timestamp and user."}
                        )
                elif previous["is_void"] is True and self.is_void is True:
                    if previous["void_reason"] != self.void_reason:
                        raise ValidationError(
                            "Voided payment metadata cannot be changed after voiding."
                        )
        self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Payment records are historical and cannot be deleted.")

    @property
    def valid_total(self):
        return (
            Payment.objects.filter(voucher_id=self.voucher_id, is_void=False)
            .aggregate(total=Sum("amount"))["total"]
            or Decimal("0.00")
        )

    @property
    def remaining_balance(self):
        return max(self.voucher.amount_due - self.valid_total, Decimal("0.00"))

    def void(self, *, reason, voided_by):
        if self.is_void:
            raise ValidationError({"detail": "This payment has already been voided."})
        if not str(reason or "").strip():
            raise ValidationError({"void_reason": "A meaningful void reason is required."})
        self.is_void = True
        self.void_reason = str(reason).strip()
        self.voided_at = timezone.now()
        self.voided_by = voided_by
        self.save(update_fields=["is_void", "void_reason", "voided_at", "voided_by", "updated_at"])
        return self

    def __str__(self):
        return f"Payment {self.pk} - {self.voucher}"

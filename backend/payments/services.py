from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone

from fees.models import Voucher

from .models import Payment


@transaction.atomic
def record_payment(*, voucher_id, amount, payment_date, reference="", notes=""):
    try:
        voucher = Voucher.objects.select_for_update().get(pk=voucher_id)
    except Voucher.DoesNotExist as error:
        raise ValidationError({"voucher": "The selected voucher does not exist."}) from error

    if voucher.is_void:
        raise ValidationError({"voucher": "Payments cannot be recorded against a voided voucher."})

    amount = Decimal(str(amount))
    payment = Payment(
        voucher=voucher,
        amount=amount,
        payment_date=payment_date,
        reference=reference,
        notes=notes,
    )
    try:
        payment.full_clean()
    except ValidationError:
        raise

    valid_total = (
        Payment.objects.filter(voucher_id=voucher.pk, is_void=False).aggregate(
            total=Sum("amount")
        )["total"]
        or Decimal("0.00")
    )
    if valid_total + amount > voucher.amount_due:
        raise ValidationError(
            {"amount": "This payment would exceed the remaining balance for this voucher."}
        )

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('app.allow_payment_record', 'on', true)"
            )
        payment.save()
        return payment
    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('app.allow_payment_record', '', true)"
            )


@transaction.atomic
def void_payment(*, payment_id, void_reason, voided_by):
    try:
        payment = Payment.objects.select_related("voucher").get(pk=payment_id)
    except Payment.DoesNotExist as error:
        raise ValidationError({"detail": "The selected payment does not exist."}) from error

    voucher = Voucher.objects.select_for_update().get(pk=payment.voucher_id)
    payment = Payment.objects.select_for_update().get(pk=payment_id)

    if voucher.is_void:
        raise ValidationError({"voucher": "A payment cannot be voided while its voucher is voided."})
    if payment.is_void:
        raise ValidationError({"detail": "This payment has already been voided."})

    reason = (void_reason or "").strip()
    if not reason:
        raise ValidationError({"void_reason": "A meaningful void reason is required."})

    payment.is_void = True
    payment.void_reason = reason
    payment.voided_at = timezone.now()
    payment.voided_by = voided_by
    try:
        payment.full_clean()
    except ValidationError:
        raise

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('app.allow_payment_void', 'on', true)"
            )
        payment.save(
            update_fields=[
                "is_void",
                "void_reason",
                "voided_at",
                "voided_by",
                "updated_at",
            ]
        )
        return payment
    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('app.allow_payment_void', '', true)"
            )

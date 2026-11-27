from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers

from fees.models import Voucher

from .models import Payment
from .services import record_payment


class PaymentCreateSerializer(serializers.Serializer):
    voucher = serializers.PrimaryKeyRelatedField(queryset=Voucher.objects.all())
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    payment_date = serializers.DateField()
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, trim_whitespace=True)
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, trim_whitespace=True)

    def validate_payment_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError("Payment date cannot be in the future.")
        return value

    def to_internal_value(self, data):
        allowed_fields = {"voucher", "amount", "payment_date", "reference", "notes"}
        unexpected_fields = set(data) - allowed_fields
        if unexpected_fields:
            raise serializers.ValidationError(
                {field: "This field is server-controlled and cannot be submitted." for field in sorted(unexpected_fields)}
            )
        return super().to_internal_value(data)

    def validate_voucher(self, value):
        if value.is_void:
            raise serializers.ValidationError("Payments cannot be recorded against a voided voucher.")
        return value

    def create(self, validated_data):
        try:
            return record_payment(
                voucher_id=validated_data["voucher"].pk,
                amount=validated_data["amount"],
                payment_date=validated_data["payment_date"],
                reference=validated_data.get("reference", ""),
                notes=validated_data.get("notes", ""),
            )
        except DjangoValidationError as error:
            if hasattr(error, "message_dict"):
                raise serializers.ValidationError(error.message_dict) from error
            raise serializers.ValidationError(error.messages) from error

    def to_representation(self, instance):
        return PaymentSerializer(instance, context=self.context).data


class PaymentVoidSerializer(serializers.Serializer):
    void_reason = serializers.CharField(max_length=2000, trim_whitespace=True)

    def to_internal_value(self, data):
        allowed_fields = {"void_reason"}
        unexpected_fields = set(data) - allowed_fields
        if unexpected_fields:
            raise serializers.ValidationError(
                {field: "This field is server-controlled and cannot be submitted." for field in sorted(unexpected_fields)}
            )
        return super().to_internal_value(data)

    def validate_void_reason(self, value):
        if not value.strip():
            raise serializers.ValidationError("A meaningful void reason is required.")
        return value.strip()


class PaymentSerializer(serializers.ModelSerializer):
    voucher_number = serializers.CharField(source="voucher.voucher_number", read_only=True)
    student_id = serializers.CharField(source="voucher.student.student_id", read_only=True)
    student_name = serializers.SerializerMethodField()
    voucher_amount_due = serializers.DecimalField(
        source="voucher.amount_due",
        read_only=True,
        max_digits=12,
        decimal_places=2,
    )
    remaining_balance = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    voided_by_username = serializers.CharField(source="voided_by.username", read_only=True, allow_null=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "voucher",
            "voucher_number",
            "student_id",
            "student_name",
            "voucher_amount_due",
            "amount",
            "payment_date",
            "reference",
            "notes",
            "status",
            "is_void",
            "void_reason",
            "voided_at",
            "voided_by",
            "voided_by_username",
            "remaining_balance",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_student_name(self, obj):
        return f"{obj.voucher.student.first_name} {obj.voucher.student.last_name}".strip()

    def get_remaining_balance(self, obj):
        return obj.voucher.amount_due - (
            Payment.objects.filter(voucher_id=obj.voucher_id, is_void=False).aggregate(
                total=Sum("amount")
            )["total"]
            or Decimal("0.00")
        )

    def get_status(self, obj):
        return "VOIDED" if obj.is_void else "ACTIVE"

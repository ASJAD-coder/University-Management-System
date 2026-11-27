from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Q, Sum
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from students.models import Student

from .models import (
    FeeComponent,
    FeePackage,
    FeePackageItem,
    Installment,
    StudentFeeAssignment,
    StudentFeeAssignmentItem,
    Voucher,
)
from .services import (
    create_fee_assignment,
    create_installment,
    issue_voucher,
)


class NormalizedCodeField(serializers.CharField):
    def to_internal_value(self, data):
        return super().to_internal_value(data).strip().upper()


class FeeComponentSerializer(serializers.ModelSerializer):
    code = NormalizedCodeField(
        max_length=30,
        validators=[UniqueValidator(queryset=FeeComponent.objects.all())],
    )

    class Meta:
        model = FeeComponent
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]


class FeePackageSerializer(serializers.ModelSerializer):
    program_name = serializers.CharField(source="program.name", read_only=True)
    academic_session_name = serializers.CharField(source="academic_session.name", read_only=True)
    total_amount = serializers.SerializerMethodField()

    class Meta:
        model = FeePackage
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]
        validators = []

    def get_total_amount(self, obj):
        total = getattr(obj, "items_total", None)
        if total is None:
            total = obj.items.aggregate(total=Sum("amount"))["total"]
        return f"{total or Decimal('0.00'):.2f}"

    def validate_description(self, value):
        return value.strip()

    def validate(self, attrs):
        name = attrs.get("name", getattr(self.instance, "name", None))
        program = attrs.get("program", getattr(self.instance, "program", None))
        academic_session = attrs.get(
            "academic_session",
            getattr(self.instance, "academic_session", None),
        )
        if name is not None and program is not None and academic_session is not None:
            duplicate = FeePackage.objects.filter(
                name=name.strip(),
                program=program,
                academic_session=academic_session,
                is_active=True,
            )
            if self.instance is not None:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError(
                    {"name": "An active package with this name already exists for this program and session."}
                )
        if name is not None and not name.strip():
            raise serializers.ValidationError({"name": "Name cannot be blank."})
        if self.instance is not None and not self.instance.is_active:
            raise serializers.ValidationError(
                {"is_active": "Archived fee packages cannot be changed or reactivated."}
            )
        return attrs


class FeePackageItemSerializer(serializers.ModelSerializer):
    fee_package = serializers.PrimaryKeyRelatedField(
        queryset=FeePackage.objects.filter(is_active=True)
    )
    fee_component = serializers.PrimaryKeyRelatedField(
        queryset=FeeComponent.objects.filter(is_active=True)
    )
    fee_component_name = serializers.CharField(source="fee_component.name", read_only=True)

    class Meta:
        model = FeePackageItem
        fields = "__all__"
        validators = []

    def validate_amount(self, value):
        if value < 0:
            raise serializers.ValidationError(
                "Amount must be greater than or equal to zero."
            )
        return value

    def get_fields(self):
        fields = super().get_fields()
        if isinstance(self.instance, FeePackageItem):
            current_component = self.instance.fee_component
            fields["fee_component"].queryset = FeeComponent.objects.filter(
                Q(is_active=True) | Q(pk=current_component.pk)
            )
        return fields

    def validate(self, attrs):
        fee_package = attrs.get(
            "fee_package",
            getattr(self.instance, "fee_package", None),
        )
        fee_component = attrs.get(
            "fee_component",
            getattr(self.instance, "fee_component", None),
        )
        if self.instance is not None:
            if not self.instance.fee_package.is_active:
                raise serializers.ValidationError(
                    {"fee_package": "Items on archived packages cannot be changed."}
                )
            if (
                fee_package is not None
                and fee_package.pk != self.instance.fee_package_id
            ):
                raise serializers.ValidationError(
                    {"fee_package": "An item cannot be moved to a different package."}
                )
        if fee_component is not None and not fee_component.is_active:
            unchanged_existing_component = (
                self.instance is not None
                and fee_component.pk == self.instance.fee_component_id
            )
            if not unchanged_existing_component:
                raise serializers.ValidationError(
                    {"fee_component": "Inactive fee components cannot be added to a package."}
                )
        if fee_package is not None and fee_component is not None:
            duplicate = FeePackageItem.objects.filter(
                fee_package=fee_package,
                fee_component=fee_component,
            )
            if self.instance is not None:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError(
                    {"fee_component": "This component is already included in this package."}
                )
        return attrs


class StudentFeeAssignmentItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudentFeeAssignmentItem
        fields = [
            "id",
            "fee_component",
            "fee_component_name",
            "fee_component_code",
            "package_amount",
            "amount",
            "created_at",
        ]


class StudentFeeAssignmentSerializer(serializers.ModelSerializer):
    student_id = serializers.CharField(source="student.student_id", read_only=True)
    student_name = serializers.SerializerMethodField()
    fee_package_name = serializers.CharField(
        source="fee_package.name",
        read_only=True,
    )
    program = serializers.CharField(source="fee_package.program.name", read_only=True)
    academic_session = serializers.CharField(
        source="fee_package.academic_session.name",
        read_only=True,
    )
    items = StudentFeeAssignmentItemSerializer(many=True, read_only=True)
    total_fee = serializers.SerializerMethodField()

    class Meta:
        model = StudentFeeAssignment
        fields = [
            "id",
            "student",
            "student_id",
            "student_name",
            "fee_package",
            "fee_package_name",
            "program",
            "academic_session",
            "assigned_at",
            "status",
            "notes",
            "items",
            "total_fee",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_student_name(self, obj):
        return f"{obj.student.first_name} {obj.student.last_name}".strip()

    def get_total_fee(self, obj):
        return obj.total_fee


class StudentFeeAssignmentCreateSerializer(serializers.Serializer):
    student = serializers.PrimaryKeyRelatedField(queryset=Student.objects.all())
    fee_package = serializers.PrimaryKeyRelatedField(queryset=FeePackage.objects.all())
    notes = serializers.CharField(required=False, allow_blank=True)
    amount_overrides = serializers.DictField(
        child=serializers.DecimalField(max_digits=12, decimal_places=2),
        required=False,
        allow_empty=True,
    )

    def validate_amount_overrides(self, value):
        invalid_keys = [key for key in value if not key.isdecimal()]
        if invalid_keys:
            raise serializers.ValidationError(
                "Override keys must be fee component IDs."
            )
        return value

    def create(self, validated_data):
        student = validated_data.pop("student")
        fee_package = validated_data.pop("fee_package")
        try:
            return create_fee_assignment(
                student_id=student.pk,
                fee_package_id=fee_package.pk,
                **validated_data,
            )
        except ValidationError as error:
            if hasattr(error, "message_dict"):
                raise serializers.ValidationError(error.message_dict) from error
            raise serializers.ValidationError(error.messages) from error

    def to_representation(self, instance):
        return StudentFeeAssignmentSerializer(
            instance,
            context=self.context,
        ).data


class InstallmentCreateSerializer(serializers.Serializer):
    student_fee_assignment = serializers.PrimaryKeyRelatedField(
        queryset=StudentFeeAssignment.objects.all()
    )
    installment_number = serializers.IntegerField(min_value=1)
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )
    voucher_issue_date = serializers.DateField()
    due_date = serializers.DateField()
    notes = serializers.CharField(required=False, allow_blank=True)

    def to_internal_value(self, data):
        allowed_fields = {
            "student_fee_assignment",
            "installment_number",
            "amount",
            "voucher_issue_date",
            "due_date",
            "notes",
        }
        unexpected_fields = set(data) - allowed_fields
        if unexpected_fields:
            raise serializers.ValidationError(
                {
                    field: "This field is not accepted."
                    for field in sorted(unexpected_fields)
                }
            )
        return super().to_internal_value(data)

    def validate(self, attrs):
        if attrs["due_date"] < attrs["voucher_issue_date"]:
            raise serializers.ValidationError(
                {"due_date": "Due date cannot be earlier than voucher issue date."}
            )
        return attrs

    def create(self, validated_data):
        assignment = validated_data.pop("student_fee_assignment")
        try:
            return create_installment(
                student_fee_assignment_id=assignment.pk,
                **validated_data,
            )
        except ValidationError as error:
            if hasattr(error, "message_dict"):
                raise serializers.ValidationError(error.message_dict) from error
            raise serializers.ValidationError(error.messages) from error

    def to_representation(self, instance):
        return InstallmentSerializer(instance, context=self.context).data


class InstallmentSerializer(serializers.ModelSerializer):
    assignment_id = serializers.IntegerField(
        source="student_fee_assignment_id",
        read_only=True,
    )
    student_id = serializers.CharField(
        source="student_fee_assignment.student.student_id",
        read_only=True,
    )
    student_name = serializers.SerializerMethodField()
    fee_package = serializers.CharField(
        source="student_fee_assignment.fee_package.name",
        read_only=True,
    )
    academic_session = serializers.CharField(
        source="student_fee_assignment.fee_package.academic_session.name",
        read_only=True,
    )
    program = serializers.CharField(
        source="student_fee_assignment.fee_package.program.name",
        read_only=True,
    )
    assignment_total = serializers.SerializerMethodField()
    scheduled_installment_total = serializers.SerializerMethodField()
    remaining_installment_capacity = serializers.SerializerMethodField()

    class Meta:
        model = Installment
        fields = [
            "id",
            "student_fee_assignment",
            "assignment_id",
            "student_id",
            "student_name",
            "fee_package",
            "academic_session",
            "program",
            "installment_number",
            "amount",
            "voucher_issue_date",
            "due_date",
            "notes",
            "assignment_total",
            "scheduled_installment_total",
            "remaining_installment_capacity",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_student_name(self, obj):
        student = obj.student_fee_assignment.student
        return f"{student.first_name} {student.last_name}".strip()

    def get_assignment_total(self, obj):
        return obj.student_fee_assignment.total_fee

    def get_scheduled_installment_total(self, obj):
        return obj.student_fee_assignment.installments.aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")

    def get_remaining_installment_capacity(self, obj):
        return (
            obj.student_fee_assignment.total_fee
            - self.get_scheduled_installment_total(obj)
        )


class VoucherCreateSerializer(serializers.Serializer):
    installment = serializers.PrimaryKeyRelatedField(
        queryset=Installment.objects.all()
    )
    reference = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        trim_whitespace=True,
    )

    def to_internal_value(self, data):
        allowed_fields = {"installment", "reference"}
        unexpected_fields = set(data) - allowed_fields
        if unexpected_fields:
            raise serializers.ValidationError(
                {
                    field: "This field is server-controlled and cannot be submitted."
                    for field in sorted(unexpected_fields)
                }
            )
        return super().to_internal_value(data)

    def create(self, validated_data):
        installment = validated_data["installment"]
        try:
            return issue_voucher(
                installment_id=installment.pk,
                reference=validated_data.get("reference", ""),
            )
        except ValidationError as error:
            if hasattr(error, "message_dict"):
                raise serializers.ValidationError(error.message_dict) from error
            raise serializers.ValidationError(error.messages) from error

    def to_representation(self, instance):
        return VoucherSerializer(instance, context=self.context).data


class VoucherVoidSerializer(serializers.Serializer):
    void_reason = serializers.CharField(
        max_length=2000,
        trim_whitespace=True,
    )

    def to_internal_value(self, data):
        allowed_fields = {"void_reason"}
        unexpected_fields = set(data) - allowed_fields
        if unexpected_fields:
            raise serializers.ValidationError(
                {
                    field: "This field is server-controlled and cannot be submitted."
                    for field in sorted(unexpected_fields)
                }
            )
        return super().to_internal_value(data)

    def validate_void_reason(self, value):
        if not value.strip():
            raise serializers.ValidationError("A meaningful void reason is required.")
        return value.strip()


class VoucherSerializer(serializers.ModelSerializer):
    installment_id = serializers.IntegerField(read_only=True)
    installment_number = serializers.IntegerField(
        source="installment.installment_number",
        read_only=True,
    )
    student_id = serializers.CharField(source="student.student_id", read_only=True)
    student_name = serializers.SerializerMethodField()
    fee_package = serializers.CharField(
        source="installment.student_fee_assignment.fee_package.name",
        read_only=True,
    )
    program = serializers.CharField(
        source="installment.student_fee_assignment.fee_package.program.name",
        read_only=True,
    )
    academic_session = serializers.CharField(
        source="installment.student_fee_assignment.fee_package.academic_session.name",
        read_only=True,
    )
    status = serializers.CharField(read_only=True)
    voided_by_username = serializers.CharField(
        source="voided_by.username",
        read_only=True,
        allow_null=True,
    )
    amount_paid = serializers.SerializerMethodField()
    balance = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()

    class Meta:
        model = Voucher
        fields = [
            "id",
            "voucher_number",
            "installment",
            "installment_id",
            "installment_number",
            "student",
            "student_id",
            "student_name",
            "fee_package",
            "program",
            "academic_session",
            "amount_due",
            "amount_paid",
            "balance",
            "payment_status",
            "issue_date",
            "due_date",
            "reference",
            "status",
            "is_void",
            "void_reason",
            "voided_at",
            "voided_by",
            "voided_by_username",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_student_name(self, obj):
        return f"{obj.student.first_name} {obj.student.last_name}".strip()

    @staticmethod
    def _paid(obj):
        paid = getattr(obj, "valid_paid_total", None)
        return obj.valid_payment_total if paid is None else paid

    def get_amount_paid(self, obj):
        return f"{self._paid(obj):.2f}"

    def get_balance(self, obj):
        if obj.is_void:
            return "0.00"
        return f"{max(obj.amount_due - self._paid(obj), Decimal('0.00')):.2f}"

    def get_payment_status(self, obj):
        if obj.is_void:
            return "VOIDED"
        paid = self._paid(obj)
        if paid <= 0:
            return "UNPAID"
        if paid < obj.amount_due:
            return "PARTIALLY_PAID"
        return "PAID"

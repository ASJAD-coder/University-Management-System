from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.exceptions import ValidationError
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework import mixins
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet, ModelViewSet

from accounts.permissions import IsAuthorizedStaff, IsSuperAdmin, IsSuperAdminOrReadOnly
from audit.mixins import AuditedViewSetMixin
from audit.models import AuditLog
from audit.services import record_event

from .models import FeeComponent, FeePackage, FeePackageItem
from .serializers import (
    FeeComponentSerializer,
    FeePackageItemSerializer,
    FeePackageSerializer,
    InstallmentCreateSerializer,
    InstallmentSerializer,
    StudentFeeAssignmentCreateSerializer,
    StudentFeeAssignmentSerializer,
    VoucherCreateSerializer,
    VoucherSerializer,
    VoucherVoidSerializer,
)
from .models import Installment, StudentFeeAssignment, Voucher
from .services import void_fee_assignment, void_voucher

EXPECTED_UNIQUE_CONFLICTS = {
    "fee_component_code_unique": {
        "code": "A fee component with this code already exists."
    },
    "fee_package_name_unique_per_program_session": {
        "name": "An active package with this name already exists for this program and session."
    },
    "fee_package_component_unique": {
        "fee_component": "This component is already included in this package."
    },
}


def translate_unique_conflict(error):
    cause = error.__cause__
    diagnostic = getattr(cause, "diag", None)
    constraint_name = getattr(diagnostic, "constraint_name", None)
    if constraint_name not in EXPECTED_UNIQUE_CONFLICTS:
        constraint_name = next(
            (
                name
                for name in EXPECTED_UNIQUE_CONFLICTS
                if name in str(error)
            ),
            None,
        )
    if constraint_name is None:
        raise error
    raise ValidationError(EXPECTED_UNIQUE_CONFLICTS[constraint_name]) from error


def raise_drf_validation_error(error):
    if hasattr(error, "message_dict"):
        raise ValidationError(error.message_dict) from error
    raise ValidationError(error.messages) from error


class AdministrativeFeeViewSet(AuditedViewSetMixin, ModelViewSet):
    permission_classes = [IsSuperAdminOrReadOnly]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]

    def perform_create(self, serializer):
        try:
            with transaction.atomic():
                super().perform_create(serializer)
        except IntegrityError as error:
            translate_unique_conflict(error)

    def perform_update(self, serializer):
        try:
            with transaction.atomic():
                super().perform_update(serializer)
        except IntegrityError as error:
            translate_unique_conflict(error)


class FeeComponentViewSet(AdministrativeFeeViewSet):
    queryset = FeeComponent.objects.all()
    serializer_class = FeeComponentSerializer
    filterset_fields = ["is_active"]
    search_fields = ["name", "code", "description"]
    ordering_fields = ["name", "code", "created_at"]
    ordering = ["name", "code"]

    def perform_destroy(self, instance):
        if instance.package_items.exists():
            raise ValidationError(
                {"detail": "A fee component used by a package cannot be deleted."}
            )
        super().perform_destroy(instance)


class FeePackageViewSet(AdministrativeFeeViewSet):
    queryset = FeePackage.objects.select_related(
        "program",
        "academic_session",
    ).annotate(items_total=Sum("items__amount"))
    serializer_class = FeePackageSerializer
    filterset_fields = ["program", "academic_session", "is_active"]
    search_fields = ["name", "description", "program__name", "academic_session__name"]
    ordering_fields = ["name", "created_at"]
    ordering = ["academic_session__start_year", "program__name", "name"]

    def perform_destroy(self, instance):
        raise ValidationError(
            {"detail": "Fee packages cannot be deleted; deactivate them to preserve history."}
        )



class FeePackageItemViewSet(AdministrativeFeeViewSet):
    queryset = FeePackageItem.objects.select_related(
        "fee_package",
        "fee_component",
    )
    serializer_class = FeePackageItemSerializer
    filterset_fields = ["fee_package", "fee_component"]
    search_fields = [
        "fee_package__name",
        "fee_component__name",
        "fee_component__code",
    ]
    ordering_fields = ["amount", "fee_component__name"]
    ordering = ["fee_package", "fee_component__name"]

    def perform_destroy(self, instance):
        if not instance.fee_package.is_active:
            raise ValidationError(
                {"detail": "Items cannot be deleted from an archived fee package."}
            )
        super().perform_destroy(instance)


class StudentFeeAssignmentViewSet(
    AuditedViewSetMixin,
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    queryset = StudentFeeAssignment.objects.select_related(
        "student",
        "fee_package",
        "fee_package__program",
        "fee_package__academic_session",
    ).prefetch_related("items")
    permission_classes = [IsAuthorizedStaff]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = [
        "student__student_id",
        "student",
        "fee_package",
        "fee_package__program",
        "fee_package__academic_session",
        "status",
    ]
    search_fields = [
        "student__student_id",
        "student__first_name",
        "student__last_name",
        "fee_package__name",
    ]
    ordering_fields = ["assigned_at", "created_at", "status"]
    ordering = ["-assigned_at", "-pk"]

    def get_serializer_class(self):
        if self.action == "create":
            return StudentFeeAssignmentCreateSerializer
        return StudentFeeAssignmentSerializer

    @action(detail=True, methods=["post"], permission_classes=[IsSuperAdmin])
    def void(self, request, *args, **kwargs):
        assignment = self.get_object()
        try:
            assignment = void_fee_assignment(assignment_id=assignment.pk)
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        record_event(AuditLog.Action.VOID, request=request, obj=assignment)
        return Response(StudentFeeAssignmentSerializer(assignment).data)


class InstallmentViewSet(
    AuditedViewSetMixin,
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    queryset = Installment.objects.select_related(
        "student_fee_assignment",
        "student_fee_assignment__student",
        "student_fee_assignment__fee_package",
        "student_fee_assignment__fee_package__program",
        "student_fee_assignment__fee_package__academic_session",
    )
    permission_classes = [IsAuthorizedStaff]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = {
        "student_fee_assignment": ["exact"],
        "student_fee_assignment__student__student_id": ["exact"],
        "student_fee_assignment__status": ["exact"],
        "student_fee_assignment__fee_package__academic_session": ["exact"],
        "student_fee_assignment__fee_package__program": ["exact"],
        "installment_number": ["exact"],
        "voucher_issue_date": ["exact", "gte", "lte"],
        "due_date": ["exact", "gte", "lte"],
    }
    search_fields = [
        "student_fee_assignment__student__student_id",
        "student_fee_assignment__student__first_name",
        "student_fee_assignment__student__last_name",
        "student_fee_assignment__fee_package__name",
    ]
    ordering_fields = [
        "installment_number",
        "amount",
        "voucher_issue_date",
        "due_date",
        "created_at",
    ]
    ordering = ["student_fee_assignment", "installment_number"]

    def get_serializer_class(self):
        if self.action == "create":
            return InstallmentCreateSerializer
        return InstallmentSerializer


class VoucherViewSet(
    AuditedViewSetMixin,
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    queryset = Voucher.objects.select_related(
        "installment",
        "student",
        "voided_by",
        "installment__student_fee_assignment",
        "installment__student_fee_assignment__fee_package",
        "installment__student_fee_assignment__fee_package__program",
        "installment__student_fee_assignment__fee_package__academic_session",
    ).annotate(
        valid_paid_total=Coalesce(
            Sum("payments__amount", filter=Q(payments__is_void=False)),
            Value(Decimal("0.00")),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )
    )
    permission_classes = [IsAuthorizedStaff]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = {
        "installment": ["exact"],
        "student": ["exact"],
        "installment__student_fee_assignment__fee_package__academic_session": ["exact"],
        "installment__student_fee_assignment__fee_package__program": ["exact"],
        "is_void": ["exact"],
        "issue_date": ["exact", "gte", "lte"],
        "due_date": ["exact", "gte", "lte"],
    }
    search_fields = [
        "voucher_number",
        "student__student_id",
        "student__first_name",
        "student__last_name",
        "installment__student_fee_assignment__fee_package__name",
        "reference",
    ]
    ordering_fields = [
        "voucher_number",
        "amount_due",
        "issue_date",
        "due_date",
        "created_at",
    ]
    ordering = ["-created_at", "-pk"]

    def get_serializer_class(self):
        if self.action == "create":
            return VoucherCreateSerializer
        if self.action == "void":
            return VoucherVoidSerializer
        return VoucherSerializer

    @action(detail=True, methods=["post"], permission_classes=[IsSuperAdmin])
    def void(self, request, *args, **kwargs):
        voucher = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data["void_reason"]
        try:
            voucher = void_voucher(
                voucher_id=voucher.pk,
                void_reason=reason,
                voided_by=request.user,
            )
        except DjangoValidationError as error:
            raise_drf_validation_error(error)
        record_event(
            AuditLog.Action.VOID,
            request=request,
            obj=voucher,
            summary=f"Voided voucher {voucher.voucher_number}. Reason: {reason}",
        )
        return Response(VoucherSerializer(voucher).data)

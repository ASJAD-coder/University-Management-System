from django.core.exceptions import ValidationError as DjangoValidationError
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import mixins
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from accounts.permissions import IsAuthorizedStaff, IsSuperAdmin
from audit.mixins import AuditedViewSetMixin
from audit.models import AuditLog
from audit.services import record_event

from .models import Payment
from .serializers import PaymentCreateSerializer, PaymentSerializer, PaymentVoidSerializer
from .services import void_payment


class PaymentViewSet(
    AuditedViewSetMixin,
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    queryset = Payment.objects.select_related(
        "voucher",
        "voucher__student",
        "voucher__student__program",
        "voucher__student__academic_session",
        "voided_by",
    )
    permission_classes = [IsAuthorizedStaff]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = {
        "voucher": ["exact"],
        "voucher__voucher_number": ["exact"],
        "voucher__student": ["exact"],
        "voucher__student__student_id": ["exact"],
        "is_void": ["exact"],
        "payment_date": ["exact", "gte", "lte"],
        "amount": ["exact", "gte", "lte"],
    }
    search_fields = [
        "voucher__voucher_number",
        "voucher__student__student_id",
        "voucher__student__first_name",
        "voucher__student__last_name",
        "reference",
        "notes",
    ]
    ordering_fields = ["payment_date", "amount", "created_at"]
    ordering = ["-payment_date", "-pk"]

    def get_serializer_class(self):
        if self.action == "create":
            return PaymentCreateSerializer
        if self.action == "void":
            return PaymentVoidSerializer
        return PaymentSerializer

    @action(detail=True, methods=["post"], permission_classes=[IsSuperAdmin])
    def void(self, request, *args, **kwargs):
        payment = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data["void_reason"]
        try:
            payment = void_payment(
                payment_id=payment.pk,
                void_reason=reason,
                voided_by=request.user,
            )
        except DjangoValidationError as error:
            if hasattr(error, "message_dict"):
                raise ValidationError(error.message_dict) from error
            raise ValidationError(error.messages) from error
        record_event(
            AuditLog.Action.VOID,
            request=request,
            obj=payment,
            summary=f"Voided payment of {payment.amount} on {payment.voucher}. Reason: {reason}",
        )
        return Response(PaymentSerializer(payment).data)

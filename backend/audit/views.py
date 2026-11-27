from django_filters import rest_framework as filters
from rest_framework.filters import SearchFilter
from rest_framework.response import Response
from rest_framework.serializers import ModelSerializer
from rest_framework.viewsets import ReadOnlyModelViewSet

from accounts.permissions import IsSuperAdmin

from .models import AuditLog

MAX_AUDIT_ROWS = 500


class AuditLogSerializer(ModelSerializer):
    class Meta:
        model = AuditLog
        fields = [
            "id",
            "created_at",
            "actor_username",
            "action",
            "object_type",
            "object_id",
            "summary",
            "ip_address",
        ]
        read_only_fields = fields


class AuditLogFilter(filters.FilterSet):
    date_from = filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    date_to = filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    class Meta:
        model = AuditLog
        fields = ["action", "date_from", "date_to"]


class AuditLogViewSet(ReadOnlyModelViewSet):
    queryset = AuditLog.objects.all()
    serializer_class = AuditLogSerializer
    permission_classes = [IsSuperAdmin]
    filter_backends = [filters.DjangoFilterBackend, SearchFilter]
    filterset_class = AuditLogFilter
    search_fields = ["actor_username", "summary", "object_type", "ip_address"]

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())[:MAX_AUDIT_ROWS]
        return Response(self.get_serializer(queryset, many=True).data)

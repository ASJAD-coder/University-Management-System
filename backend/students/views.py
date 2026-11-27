from rest_framework.viewsets import ModelViewSet

from accounts.permissions import IsSuperAdminOrReadOnly
from audit.mixins import AuditedViewSetMixin

from .models import Student
from .serializers import StudentSerializer


class StudentViewSet(AuditedViewSetMixin, ModelViewSet):
    queryset = Student.objects.select_related(
        "program",
        "academic_session",
        "current_semester",
    )
    serializer_class = StudentSerializer
    permission_classes = [IsSuperAdminOrReadOnly]

from rest_framework.viewsets import ModelViewSet

from accounts.permissions import IsSuperAdminOrReadOnly
from audit.mixins import AuditedViewSetMixin

from .models import AcademicSession, Department, Program, Semester
from .serializers import (
    AcademicSessionSerializer,
    DepartmentSerializer,
    ProgramSerializer,
    SemesterSerializer,
)


class AcademicSessionViewSet(AuditedViewSetMixin, ModelViewSet):
    queryset = AcademicSession.objects.all()
    serializer_class = AcademicSessionSerializer
    permission_classes = [IsSuperAdminOrReadOnly]


class SemesterViewSet(AuditedViewSetMixin, ModelViewSet):
    queryset = Semester.objects.select_related("academic_session")
    serializer_class = SemesterSerializer
    permission_classes = [IsSuperAdminOrReadOnly]


class DepartmentViewSet(AuditedViewSetMixin, ModelViewSet):
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer
    permission_classes = [IsSuperAdminOrReadOnly]


class ProgramViewSet(AuditedViewSetMixin, ModelViewSet):
    queryset = Program.objects.select_related("department")
    serializer_class = ProgramSerializer
    permission_classes = [IsSuperAdminOrReadOnly]

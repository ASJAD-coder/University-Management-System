from rest_framework.routers import DefaultRouter

from .api_views import (
    AcademicSessionViewSet,
    DepartmentViewSet,
    ProgramViewSet,
    SemesterViewSet,
)

router = DefaultRouter()
router.register("academic-sessions", AcademicSessionViewSet, basename="academic-session")
router.register("semesters", SemesterViewSet, basename="semester")
router.register("departments", DepartmentViewSet, basename="department")
router.register("programs", ProgramViewSet, basename="program")

urlpatterns = router.urls

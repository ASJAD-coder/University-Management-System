from rest_framework.routers import DefaultRouter

from .views import (
    FeeComponentViewSet,
    FeePackageItemViewSet,
    FeePackageViewSet,
    InstallmentViewSet,
    StudentFeeAssignmentViewSet,
    VoucherViewSet,
)

router = DefaultRouter()
router.register("fee-components", FeeComponentViewSet, basename="fee-component")
router.register("fee-packages", FeePackageViewSet, basename="fee-package")
router.register("fee-package-items", FeePackageItemViewSet, basename="fee-package-item")
router.register(
    "student-fee-assignments",
    StudentFeeAssignmentViewSet,
    basename="student-fee-assignment",
)
router.register("installments", InstallmentViewSet, basename="installment")
router.register("vouchers", VoucherViewSet, basename="voucher")

urlpatterns = router.urls

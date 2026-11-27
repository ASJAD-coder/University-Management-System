from django.urls import path

from .views import FinancialReportView, StudentFinancialHistoryView

urlpatterns = [
    path("financial/", FinancialReportView.as_view(), name="financial-report"),
    path(
        "student-history/",
        StudentFinancialHistoryView.as_view(),
        name="student-financial-history",
    ),
]

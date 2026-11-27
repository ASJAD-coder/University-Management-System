from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAuthorizedStaff
from .selectors import financial_report, student_financial_history
from .serializers import FinancialReportQuerySerializer


class FinancialReportView(APIView):
    permission_classes = [IsAuthorizedStaff]

    def get(self, request):
        serializer = FinancialReportQuerySerializer(data=request.query_params)
        if not serializer.is_valid():
            raise ValidationError(serializer.errors)
        return Response(financial_report(serializer.validated_data))


class StudentFinancialHistoryView(APIView):
    permission_classes = [IsAuthorizedStaff]

    def get(self, request):
        serializer = FinancialReportQuerySerializer(data=request.query_params)
        if not serializer.is_valid():
            raise ValidationError(serializer.errors)
        student_id = serializer.validated_data.get("student")
        if student_id is None:
            raise ValidationError({"student": "This query parameter is required."})
        return Response(
            student_financial_history(student_id, serializer.validated_data)
        )

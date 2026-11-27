from rest_framework import serializers

from academic.models import AcademicSession, Semester
from students.models import Student


class FinancialReportQuerySerializer(serializers.Serializer):
    academic_session = serializers.IntegerField(required=False, min_value=1)
    semester = serializers.IntegerField(required=False, min_value=1)
    student = serializers.IntegerField(required=False, min_value=1)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)

    def to_internal_value(self, data):
        allowed_fields = {
            "academic_session",
            "semester",
            "student",
            "date_from",
            "date_to",
        }
        unexpected_fields = set(data) - allowed_fields
        if unexpected_fields:
            raise serializers.ValidationError(
                {
                    field: "This query parameter is not supported."
                    for field in sorted(unexpected_fields)
                }
            )
        return super().to_internal_value(data)

    def validate_academic_session(self, value):
        if not AcademicSession.objects.filter(pk=value).exists():
            raise serializers.ValidationError("Academic session does not exist.")
        return value

    def validate_semester(self, value):
        if not Semester.objects.filter(pk=value).exists():
            raise serializers.ValidationError("Semester does not exist.")
        return value

    def validate_student(self, value):
        if not Student.objects.filter(pk=value).exists():
            raise serializers.ValidationError("Student does not exist.")
        return value

    def validate(self, attrs):
        date_from = attrs.get("date_from")
        date_to = attrs.get("date_to")
        if date_from and date_to and date_from > date_to:
            raise serializers.ValidationError(
                {"date_to": "End date must be on or after start date."}
            )
        semester_id = attrs.get("semester")
        academic_session_id = attrs.get("academic_session")
        if semester_id and academic_session_id:
            if not Semester.objects.filter(
                pk=semester_id,
                academic_session_id=academic_session_id,
            ).exists():
                raise serializers.ValidationError(
                    {"semester": "The semester must belong to the selected academic session."}
                )
        return attrs

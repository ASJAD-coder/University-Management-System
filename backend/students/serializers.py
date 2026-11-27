import re
from datetime import date, timedelta

from django.utils import timezone
from rest_framework import serializers

from .models import Student

STUDENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/-]{1,31}$")
NAME_PATTERN = re.compile(r"^[^\W\d_]+(?:[ .'-]+[^\W\d_]+)*\.?$")
PHONE_PATTERN = re.compile(r"^\+?[0-9][0-9 -]{6,18}[0-9]$")
EARLIEST_ADMISSION = date(1950, 1, 1)


class StudentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Student
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_student_id(self, value):
        value = value.strip()
        if not STUDENT_ID_PATTERN.match(value):
            raise serializers.ValidationError(
                "Use 2-32 letters, numbers, hyphens or slashes (for example CS-2026-001)."
            )
        return value

    def _validate_name(self, value):
        value = " ".join(value.split())
        if not NAME_PATTERN.match(value):
            raise serializers.ValidationError(
                "Use letters only (spaces, apostrophes, dots and hyphens are allowed)."
            )
        return value

    def validate_first_name(self, value):
        return self._validate_name(value)

    def validate_last_name(self, value):
        return self._validate_name(value)

    def validate_email(self, value):
        return value.strip().lower()

    def validate_phone(self, value):
        value = value.strip()
        if value and not PHONE_PATTERN.match(value):
            raise serializers.ValidationError(
                "Enter a valid phone number, for example +92 300 1234567."
            )
        return value

    def validate_admission_date(self, value):
        latest = timezone.localdate() + timedelta(days=365)
        if value < EARLIEST_ADMISSION or value > latest:
            raise serializers.ValidationError(
                "Admission date must be after 1950 and not more than one year ahead."
            )
        return value

    def validate(self, attrs):
        academic_session = attrs.get(
            "academic_session",
            getattr(self.instance, "academic_session", None),
        )
        current_semester = attrs.get(
            "current_semester",
            getattr(self.instance, "current_semester", None),
        )
        if (
            current_semester is not None
            and academic_session is not None
            and current_semester.academic_session_id != academic_session.pk
        ):
            raise serializers.ValidationError(
                {
                    "current_semester": (
                        "The current semester must belong to the student's "
                        "academic session."
                    )
                }
            )
        if self.instance is not None and self.instance.fee_assignments.exists():
            for field in ("program", "academic_session"):
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError(
                        {field: "This cannot be changed because the student already has fee records."}
                    )
        return attrs

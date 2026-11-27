from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from .models import AcademicSession, Department, Program, Semester


class NormalizedCodeField(serializers.CharField):
    def to_internal_value(self, data):
        return super().to_internal_value(data).strip().upper()


class TrimmedNameMixin:
    def validate_name(self, value):
        value = " ".join(value.split())
        if not value:
            raise serializers.ValidationError("Name cannot be blank.")
        return value


class AcademicSessionSerializer(TrimmedNameMixin, serializers.ModelSerializer):
    start_year = serializers.IntegerField(min_value=1950, max_value=2100)
    end_year = serializers.IntegerField(min_value=1951, max_value=2110)

    class Meta:
        model = AcademicSession
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        start_year = attrs.get("start_year", getattr(self.instance, "start_year", None))
        end_year = attrs.get("end_year", getattr(self.instance, "end_year", None))
        if start_year is not None and end_year is not None:
            if end_year <= start_year:
                raise serializers.ValidationError(
                    {"end_year": "The end year must be greater than the start year."}
                )
            if end_year - start_year > 10:
                raise serializers.ValidationError(
                    {"end_year": "A session cannot be longer than 10 years."}
                )
        return attrs


class SemesterSerializer(TrimmedNameMixin, serializers.ModelSerializer):
    number = serializers.IntegerField(min_value=1, max_value=20)

    class Meta:
        model = Semester
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]
        validators = []

    def validate(self, attrs):
        number = attrs.get("number", getattr(self.instance, "number", None))
        academic_session = attrs.get(
            "academic_session",
            getattr(self.instance, "academic_session", None),
        )
        if number is not None and academic_session is not None:
            duplicate = Semester.objects.filter(
                academic_session=academic_session,
                number=number,
            )
            if self.instance is not None:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError(
                    {"number": "This semester number already exists in this session."}
                )
        return attrs


class DepartmentSerializer(TrimmedNameMixin, serializers.ModelSerializer):
    code = NormalizedCodeField(
        max_length=20,
        validators=[UniqueValidator(queryset=Department.objects.all())],
    )

    class Meta:
        model = Department
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]


class ProgramSerializer(TrimmedNameMixin, serializers.ModelSerializer):
    code = NormalizedCodeField(
        max_length=20,
        validators=[UniqueValidator(queryset=Program.objects.all())],
    )
    duration_years = serializers.IntegerField(min_value=1, max_value=10)

    class Meta:
        model = Program
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]
        validators = []

    def validate(self, attrs):
        name = attrs.get("name", getattr(self.instance, "name", None))
        department = attrs.get(
            "department",
            getattr(self.instance, "department", None),
        )
        if name is not None and department is not None:
            duplicate = Program.objects.filter(name=name, department=department)
            if self.instance is not None:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError(
                    {"name": "This program name already exists in this department."}
                )
        return attrs

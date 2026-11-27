from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class AcademicSession(models.Model):
    name = models.CharField(max_length=30, unique=True)
    start_year = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    end_year = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-start_year", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(start_year__gt=0),
                name="academic_session_start_year_positive",
            ),
            models.CheckConstraint(
                condition=Q(end_year__gt=0),
                name="academic_session_end_year_positive",
            ),
            models.CheckConstraint(
                condition=Q(end_year__gt=models.F("start_year")),
                name="academic_session_end_after_start",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.start_year is not None
            and self.end_year is not None
            and self.end_year <= self.start_year
        ):
            raise ValidationError(
                {"end_year": "The end year must be greater than the start year."}
            )

    def __str__(self):
        return self.name


class Semester(models.Model):
    name = models.CharField(max_length=50)
    number = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    academic_session = models.ForeignKey(
        AcademicSession,
        on_delete=models.PROTECT,
        related_name="semesters",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["academic_session__start_year", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["academic_session", "number"],
                name="semester_number_unique_per_session",
            ),
            models.UniqueConstraint(
                fields=["id", "academic_session"],
                name="semester_id_session_unique",
            ),
            models.CheckConstraint(
                condition=Q(number__gt=0),
                name="semester_number_positive",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.academic_session})"


class Department(models.Model):
    name = models.CharField(max_length=150, unique=True)
    code = models.CharField(max_length=20, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def clean(self):
        super().clean()
        if self.code:
            self.code = self.code.strip().upper()

    def save(self, *args, **kwargs):
        if self.code:
            self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Program(models.Model):
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=20, unique=True)
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="programs",
    )
    duration_years = models.PositiveIntegerField(
        validators=[MinValueValidator(1)]
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["department", "name"],
                name="program_name_unique_per_department",
            ),
            models.CheckConstraint(
                condition=Q(duration_years__gt=0),
                name="program_duration_positive",
            ),
        ]

    def clean(self):
        super().clean()
        if self.code:
            self.code = self.code.strip().upper()

    def save(self, *args, **kwargs):
        if self.code:
            self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

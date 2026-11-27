from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from academic.models import AcademicSession, Program, Semester


class Student(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"
        GRADUATED = "GRADUATED", "Graduated"
        SUSPENDED = "SUSPENDED", "Suspended"

    student_id = models.CharField(max_length=32, unique=True)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    program = models.ForeignKey(
        Program,
        on_delete=models.PROTECT,
        related_name="students",
    )
    academic_session = models.ForeignKey(
        AcademicSession,
        on_delete=models.PROTECT,
        related_name="students",
    )
    current_semester = models.ForeignKey(
        Semester,
        on_delete=models.PROTECT,
        related_name="students",
        blank=True,
        null=True,
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    admission_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name", "student_id"]
        indexes = [
            models.Index(
                fields=["last_name", "first_name"],
                name="student_name_idx",
            ),
            models.Index(fields=["email"], name="student_email_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["ACTIVE", "INACTIVE", "GRADUATED", "SUSPENDED"]),
                name="student_status_valid",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.current_semester_id is not None
            and self.academic_session_id is not None
        ):
            semester_session_id = Semester.objects.filter(
                pk=self.current_semester_id
            ).values_list("academic_session_id", flat=True).first()
            if (
                semester_session_id is not None
                and semester_session_id != self.academic_session_id
            ):
                raise ValidationError(
                    {
                        "current_semester": (
                            "The current semester must belong to the student's "
                            "academic session."
                        )
                    }
                )

    def __str__(self):
        return f"{self.student_id} - {self.first_name} {self.last_name}"

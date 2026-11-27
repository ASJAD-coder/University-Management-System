from django.contrib import admin

from .models import Student


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = (
        "student_id",
        "first_name",
        "last_name",
        "program",
        "academic_session",
        "current_semester",
        "status",
        "admission_date",
    )
    list_filter = ("status", "academic_session", "program__department")
    search_fields = (
        "student_id",
        "first_name",
        "last_name",
        "email",
        "phone",
        "program__name",
    )
    ordering = ("last_name", "first_name", "student_id")

from django.contrib import admin

from .models import AcademicSession, Department, Program, Semester


@admin.register(AcademicSession)
class AcademicSessionAdmin(admin.ModelAdmin):
    list_display = ("name", "start_year", "end_year", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name",)
    ordering = ("-start_year", "name")


@admin.register(Semester)
class SemesterAdmin(admin.ModelAdmin):
    list_display = ("name", "number", "academic_session", "is_active")
    list_filter = ("is_active", "academic_session")
    search_fields = ("name", "academic_session__name")
    ordering = ("academic_session__start_year", "number")


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "code")
    ordering = ("name",)


@admin.register(Program)
class ProgramAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "department", "duration_years", "is_active")
    list_filter = ("is_active", "department")
    search_fields = ("name", "code", "department__name")
    ordering = ("name",)

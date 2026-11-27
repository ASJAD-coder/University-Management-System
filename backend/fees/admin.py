from django.contrib import admin

from .models import (
    FeeComponent,
    FeePackage,
    FeePackageItem,
    Installment,
    StudentFeeAssignment,
    StudentFeeAssignmentItem,
    Voucher,
)


@admin.register(FeeComponent)
class FeeComponentAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "is_active", "created_at"]
    list_filter = ["is_active"]
    search_fields = ["name", "code", "description"]


class FeePackageItemInline(admin.TabularInline):
    model = FeePackageItem
    extra = 0


@admin.register(FeePackage)
class FeePackageAdmin(admin.ModelAdmin):
    list_display = ["name", "program", "academic_session", "is_active"]
    list_filter = ["is_active", "academic_session", "program"]
    search_fields = ["name", "program__name", "academic_session__name"]
    inlines = [FeePackageItemInline]


@admin.register(FeePackageItem)
class FeePackageItemAdmin(admin.ModelAdmin):
    list_display = ["fee_package", "fee_component", "amount"]
    list_filter = ["fee_component", "fee_package__academic_session"]
    search_fields = ["fee_package__name", "fee_component__name", "fee_component__code"]


class StudentFeeAssignmentItemInline(admin.TabularInline):
    model = StudentFeeAssignmentItem
    extra = 0
    can_delete = False
    readonly_fields = [
        "fee_component",
        "fee_component_name",
        "fee_component_code",
        "package_amount",
        "amount",
        "created_at",
    ]

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(StudentFeeAssignment)
class StudentFeeAssignmentAdmin(admin.ModelAdmin):
    list_display = [
        "student",
        "fee_package",
        "status",
        "assigned_at",
        "total_fee",
    ]
    list_filter = ["status", "fee_package__academic_session", "fee_package__program"]
    search_fields = [
        "student__student_id",
        "student__first_name",
        "student__last_name",
        "fee_package__name",
    ]
    readonly_fields = [
        "student",
        "fee_package",
        "assigned_at",
        "status",
        "notes",
        "snapshot_locked",
        "created_at",
        "updated_at",
        "total_fee",
    ]
    inlines = [StudentFeeAssignmentItemInline]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Total fee")
    def total_fee(self, obj):
        return obj.total_fee


@admin.register(Installment)
class InstallmentAdmin(admin.ModelAdmin):
    list_display = [
        "student_fee_assignment",
        "installment_number",
        "amount",
        "voucher_issue_date",
        "due_date",
    ]
    list_filter = [
        "voucher_issue_date",
        "due_date",
        "student_fee_assignment__status",
        "student_fee_assignment__fee_package__academic_session",
    ]
    search_fields = [
        "student_fee_assignment__student__student_id",
        "student_fee_assignment__student__first_name",
        "student_fee_assignment__student__last_name",
        "student_fee_assignment__fee_package__name",
    ]
    readonly_fields = [
        "student_fee_assignment",
        "installment_number",
        "amount",
        "voucher_issue_date",
        "due_date",
        "notes",
        "created_at",
        "updated_at",
    ]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Voucher)
class VoucherAdmin(admin.ModelAdmin):
    list_display = [
        "voucher_number",
        "installment",
        "student",
        "amount_due",
        "issue_date",
        "due_date",
        "status",
    ]
    list_filter = ["is_void", "issue_date", "due_date"]
    search_fields = [
        "voucher_number",
        "student__student_id",
        "student__first_name",
        "student__last_name",
        "reference",
    ]
    readonly_fields = [
        "voucher_number",
        "installment",
        "student",
        "amount_due",
        "issue_date",
        "due_date",
        "reference",
        "is_void",
        "void_reason",
        "voided_at",
        "voided_by",
        "created_at",
        "updated_at",
    ]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

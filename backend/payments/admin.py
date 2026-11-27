from django.contrib import admin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "voucher",
        "amount",
        "payment_date",
        "is_void",
        "voided_by",
        "created_at",
    ]
    list_filter = ["is_void", "payment_date"]
    search_fields = [
        "voucher__voucher_number",
        "reference",
        "notes",
    ]
    readonly_fields = [
        "voucher",
        "amount",
        "payment_date",
        "reference",
        "notes",
        "is_void",
        "void_reason",
        "voided_at",
        "voided_by",
        "created_at",
        "updated_at",
    ]
    actions = []

    def has_delete_permission(self, request, obj=None):
        return False

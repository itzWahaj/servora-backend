from django.contrib import admin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("order", "method", "status", "amount", "transaction_id", "paid_at")
    list_filter = ("method", "status")
    search_fields = ("transaction_id", "order__order_number")
    readonly_fields = ("gateway_response",)

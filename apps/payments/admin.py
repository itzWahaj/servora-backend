from django.contrib import admin

from .models import Payment, RestaurantPaymentSettings


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "order",
        "method",
        "status",
        "amount",
        "transaction_id",
        "paid_at",
    )
    list_filter = ("method", "status")
    search_fields = ("transaction_id", "order__order_number")
    readonly_fields = ("gateway_response", "proof_image")


@admin.register(RestaurantPaymentSettings)
class RestaurantPaymentSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "restaurant",
        "jazzcash_enabled",
        "easypaisa_enabled",
        "jazzcash_transfer_enabled",
        "easypaisa_transfer_enabled",
        "updated_at",
    )
    search_fields = ("restaurant__name", "restaurant__slug")
    readonly_fields = ("created_at", "updated_at")

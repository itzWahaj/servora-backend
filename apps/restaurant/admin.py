from django.contrib import admin

from .models import PlatformAuditLog, Restaurant, RestaurantTable, Voucher


@admin.register(Restaurant)
class RestaurantAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "facebook_url", "is_active", "is_accepting_orders", "delivery_fee")
    prepopulated_fields = {"slug": ("name",)}
    list_filter = ("is_active", "is_accepting_orders")
    search_fields = ("name", "phone", "website", "facebook_url", "instagram_url")


@admin.register(RestaurantTable)
class RestaurantTableAdmin(admin.ModelAdmin):
    list_display = ("label", "restaurant", "is_active", "sort_order")
    list_filter = ("is_active", "restaurant")
    search_fields = ("label", "restaurant__name")


@admin.register(Voucher)
class VoucherAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "restaurant",
        "discount_type",
        "discount_value",
        "uses_count",
        "max_uses",
        "is_active",
        "allow_guests",
        "allow_customers",
        "valid_until",
    )
    list_filter = (
        "is_active",
        "allow_guests",
        "allow_customers",
        "discount_type",
        "restaurant",
    )
    search_fields = ("code", "description", "restaurant__name")
    raw_id_fields = ("restaurant",)
    # Prefer restaurant ops API (/api/restaurant/vouchers/) for day-to-day use;
    # Django admin remains a platform fallback.


@admin.register(PlatformAuditLog)
class PlatformAuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "summary", "restaurant", "actor", "ip_address")
    list_filter = ("action",)
    search_fields = ("summary", "restaurant__name", "actor__email")
    readonly_fields = (
        "actor",
        "restaurant",
        "action",
        "summary",
        "metadata",
        "ip_address",
        "created_at",
    )

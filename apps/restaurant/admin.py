from django.contrib import admin

from .models import PlatformAuditLog, Restaurant, RestaurantTable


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

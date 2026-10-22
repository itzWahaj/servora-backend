from django.contrib import admin

from .models import Restaurant


@admin.register(Restaurant)
class RestaurantAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "facebook_url", "is_active", "is_accepting_orders", "delivery_fee")
    prepopulated_fields = {"slug": ("name",)}
    list_filter = ("is_active", "is_accepting_orders")
    search_fields = ("name", "phone", "website", "facebook_url", "instagram_url")

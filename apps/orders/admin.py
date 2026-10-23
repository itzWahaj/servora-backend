from django.contrib import admin

from .models import Order, OrderItem, OrderItemModifier, OrderRating


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("item_name", "unit_price", "quantity", "total_price")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number", "customer", "restaurant", "status",
        "order_type", "total", "placed_at",
    )
    list_filter = ("status", "order_type", "restaurant")
    search_fields = ("order_number", "customer__email")
    readonly_fields = ("order_number", "placed_at", "confirmed_at", "delivered_at")
    inlines = [OrderItemInline]
    date_hierarchy = "placed_at"


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ("order", "item_name", "quantity", "unit_price", "total_price")


@admin.register(OrderRating)
class OrderRatingAdmin(admin.ModelAdmin):
    list_display = ("order", "score", "created_at")
    list_filter = ("score",)

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    User,
    CustomerProfile,
    StaffProfile,
    Address,
    FavoriteItem,
    RestaurantMembership,
    DevicePushToken,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("email", "phone", "role", "is_active", "is_staff", "created_at")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("email", "phone")
    ordering = ("-created_at",)
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal Info", {"fields": ("phone", "role")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
    )
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("email", "phone", "role", "password1", "password2"),
        }),
    )


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ("full_name", "user", "loyalty_points", "created_at")
    search_fields = ("full_name", "user__email")


@admin.register(FavoriteItem)
class FavoriteItemAdmin(admin.ModelAdmin):
    list_display = ("user", "menu_item", "created_at")
    search_fields = ("user__email", "menu_item__name")


@admin.register(StaffProfile)
class StaffProfileAdmin(admin.ModelAdmin):
    list_display = ("full_name", "staff_role", "user", "created_at")
    list_filter = ("staff_role",)


@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):
    list_display = ("user", "label", "address_line_1", "city", "is_default")
    list_filter = ("label", "city", "is_default")


@admin.register(RestaurantMembership)
class RestaurantMembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "restaurant", "role", "is_active", "created_at")
    list_filter = ("role", "is_active", "restaurant")
    search_fields = ("user__email", "restaurant__name", "restaurant__slug")
    raw_id_fields = ("user", "restaurant")


@admin.register(DevicePushToken)
class DevicePushTokenAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "platform",
        "provider",
        "is_active",
        "last_seen_at",
        "created_at",
    )
    list_filter = ("platform", "provider", "is_active")
    search_fields = ("user__email", "token")
    raw_id_fields = ("user",)

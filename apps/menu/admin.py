from django.contrib import admin

from .models import Category, MenuItem, ItemModifier, MenuItemImage


class MenuItemInline(admin.TabularInline):
    model = MenuItem
    extra = 0
    fields = ("name", "price", "is_available", "is_featured", "sort_order")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "restaurant", "sort_order", "is_active", "active_items_count")
    list_filter = ("restaurant", "is_active")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [MenuItemInline]


class ItemModifierInline(admin.TabularInline):
    model = ItemModifier
    extra = 0


class MenuItemImageInline(admin.TabularInline):
    model = MenuItemImage
    extra = 0


@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "is_available", "is_featured", "sort_order")
    list_filter = ("category", "is_available", "is_featured")
    search_fields = ("name", "description")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ItemModifierInline, MenuItemImageInline]


@admin.register(ItemModifier)
class ItemModifierAdmin(admin.ModelAdmin):
    list_display = ("menu_item", "group_name", "name", "price_adjustment", "is_available")
    list_filter = ("group_name", "is_available")

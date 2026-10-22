from rest_framework import serializers

from .models import Category, MenuItem, ItemModifier, MenuItemImage


class ItemModifierSerializer(serializers.ModelSerializer):
    price_adjustment = serializers.FloatField()

    class Meta:
        model = ItemModifier
        fields = (
            "id",
            "group_name",
            "name",
            "price_adjustment",
            "is_default",
            "sort_order",
            "max_selections",
            "is_available",
        )


class MenuItemImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = MenuItemImage
        fields = ("id", "image", "is_primary", "sort_order")


class MenuItemSerializer(serializers.ModelSerializer):
    """Full menu item serializer with nested modifiers — frontend-compatible."""

    modifiers = ItemModifierSerializer(many=True, read_only=True)
    images = MenuItemImageSerializer(many=True, read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    category_id = serializers.IntegerField(read_only=True)
    price = serializers.FloatField()
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = MenuItem
        fields = (
            "id",
            "category",
            "category_id",
            "category_name",
            "name",
            "slug",
            "description",
            "price",
            "image",
            "image_url",
            "is_available",
            "is_featured",
            "prep_time_minutes",
            "sort_order",
            "allergens",
            "tags",
            "calories",
            "modifiers",
            "images",
        )

    def get_image_url(self, obj):
        if obj.image_url:
            return obj.image_url
        if obj.image:
            request = self.context.get("request")
            url = obj.image.url
            if request:
                return request.build_absolute_uri(url)
            return url
        return ""


class MenuItemListSerializer(serializers.ModelSerializer):
    """Slim serializer for list views."""

    category_name = serializers.CharField(source="category.name", read_only=True)
    category_id = serializers.IntegerField(read_only=True)
    price = serializers.FloatField()
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = MenuItem
        fields = (
            "id",
            "category",
            "category_id",
            "category_name",
            "name",
            "slug",
            "description",
            "price",
            "image",
            "image_url",
            "is_available",
            "is_featured",
            "prep_time_minutes",
            "sort_order",
            "tags",
            "allergens",
        )

    def get_image_url(self, obj):
        if obj.image_url:
            return obj.image_url
        if obj.image:
            request = self.context.get("request")
            url = obj.image.url
            if request:
                return request.build_absolute_uri(url)
            return url
        return ""


class CategorySerializer(serializers.ModelSerializer):
    active_items_count = serializers.IntegerField(read_only=True)
    items_count = serializers.IntegerField(source="active_items_count", read_only=True)
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = (
            "id",
            "restaurant",
            "name",
            "slug",
            "description",
            "image",
            "image_url",
            "sort_order",
            "is_active",
            "active_items_count",
            "items_count",
        )

    def get_image_url(self, obj):
        if obj.image_url:
            return obj.image_url
        if obj.image:
            request = self.context.get("request")
            url = obj.image.url
            if request:
                return request.build_absolute_uri(url)
            return url
        return ""


class CategoryWithItemsSerializer(serializers.ModelSerializer):
    """Category with nested menu items — used for the full menu view."""

    items = MenuItemSerializer(many=True, read_only=True)
    active_items_count = serializers.IntegerField(read_only=True)
    items_count = serializers.IntegerField(source="active_items_count", read_only=True)
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "image",
            "image_url",
            "sort_order",
            "is_active",
            "active_items_count",
            "items_count",
            "items",
        )

    def get_image_url(self, obj):
        if obj.image_url:
            return obj.image_url
        if obj.image:
            request = self.context.get("request")
            url = obj.image.url
            if request:
                return request.build_absolute_uri(url)
            return url
        return ""


class MenuItemCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer for creating/updating menu items (admin use)."""

    class Meta:
        model = MenuItem
        fields = (
            "id",
            "category",
            "name",
            "slug",
            "description",
            "price",
            "image",
            "image_url",
            "is_available",
            "is_featured",
            "prep_time_minutes",
            "sort_order",
            "allergens",
            "tags",
            "calories",
        )

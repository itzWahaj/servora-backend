from rest_framework import serializers

from apps.menu.models import MenuItem

from .models import LoyaltyReward


class LoyaltyRewardSerializer(serializers.ModelSerializer):
    menu_item_id = serializers.SerializerMethodField()
    menu_item_name = serializers.SerializerMethodField()
    menu_item_price = serializers.SerializerMethodField()
    restaurant_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = LoyaltyReward
        fields = (
            "id",
            "restaurant_id",
            "title",
            "description",
            "points_cost",
            "image_url",
            "is_active",
            "sort_order",
            "menu_item_id",
            "menu_item_name",
            "menu_item_price",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_menu_item_id(self, obj):
        return obj.menu_item_id

    def get_menu_item_name(self, obj):
        return obj.menu_item.name if obj.menu_item_id else None

    def get_menu_item_price(self, obj):
        if not obj.menu_item_id:
            return None
        return obj.menu_item.price


class LoyaltyRewardWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=160, required=False)
    description = serializers.CharField(
        required=False, allow_blank=True, default=""
    )
    points_cost = serializers.IntegerField(required=False, min_value=1)
    image_url = serializers.URLField(required=False, allow_blank=True, default="")
    is_active = serializers.BooleanField(required=False)
    sort_order = serializers.IntegerField(required=False, min_value=0)
    menu_item_id = serializers.IntegerField(required=False, allow_null=True)

    def validate(self, attrs):
        creating = self.context.get("creating", False)
        restaurant = self.context.get("restaurant")
        if creating:
            if not attrs.get("title"):
                raise serializers.ValidationError({"title": "Required."})
            if attrs.get("points_cost") is None:
                raise serializers.ValidationError({"points_cost": "Required."})

        menu_item_id = attrs.get("menu_item_id", serializers.empty)
        if menu_item_id is serializers.empty:
            attrs.pop("menu_item", None)
        elif menu_item_id is None:
            attrs["menu_item"] = None
        else:
            try:
                item = MenuItem.objects.select_related("category").get(pk=menu_item_id)
            except MenuItem.DoesNotExist:
                raise serializers.ValidationError(
                    {"menu_item_id": "Menu item not found."}
                )
            if restaurant and item.category.restaurant_id != restaurant.id:
                raise serializers.ValidationError(
                    {"menu_item_id": "Menu item must belong to this restaurant."}
                )
            attrs["menu_item"] = item
        attrs.pop("menu_item_id", None)
        return attrs

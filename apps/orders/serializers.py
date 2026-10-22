from django.db import transaction
from rest_framework import serializers

from apps.menu.models import MenuItem, ItemModifier
from .models import Order, OrderItem, OrderItemModifier


class OrderItemModifierSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItemModifier
        fields = ("id", "item_modifier", "modifier_name", "group_name", "price_adjustment")
        read_only_fields = ("modifier_name", "group_name", "price_adjustment")


class OrderItemSerializer(serializers.ModelSerializer):
    modifiers = OrderItemModifierSerializer(many=True, read_only=True)

    class Meta:
        model = OrderItem
        fields = (
            "id", "menu_item", "item_name", "unit_price",
            "quantity", "total_price", "notes", "modifiers",
        )
        read_only_fields = ("item_name", "unit_price", "total_price")


class OrderSerializer(serializers.ModelSerializer):
    """Full order serializer with nested items."""

    items = OrderItemSerializer(many=True, read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Order
        fields = (
            "id", "order_number", "customer", "restaurant",
            "delivery_address", "status", "status_display", "order_type",
            "subtotal", "delivery_fee", "tax_amount", "discount_amount",
            "total", "special_instructions", "estimated_delivery",
            "placed_at", "confirmed_at", "preparing_at", "ready_at",
            "delivered_at", "cancelled_at", "items",
        )
        read_only_fields = (
            "id", "order_number", "customer", "subtotal", "tax_amount",
            "total", "placed_at", "confirmed_at", "preparing_at",
            "ready_at", "delivered_at", "cancelled_at",
        )


class OrderListSerializer(serializers.ModelSerializer):
    """Slim serializer for order lists."""

    status_display = serializers.CharField(source="get_status_display", read_only=True)
    items_count = serializers.IntegerField(source="items.count", read_only=True)

    class Meta:
        model = Order
        fields = (
            "id", "order_number", "status", "status_display",
            "order_type", "total", "placed_at", "items_count",
        )


# --- Order creation (from cart) ---

class OrderItemModifierCreateSerializer(serializers.Serializer):
    """Used when creating an order — references modifier by ID."""
    modifier_id = serializers.IntegerField()


class OrderItemCreateSerializer(serializers.Serializer):
    """Used when creating an order — references menu item by ID."""
    menu_item_id = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1, default=1)
    notes = serializers.CharField(required=False, default="")
    modifiers = OrderItemModifierCreateSerializer(many=True, required=False, default=[])


class OrderCreateSerializer(serializers.Serializer):
    """
    Creates an order from cart data.
    Snapshots all prices at creation time.
    """

    restaurant_id = serializers.IntegerField()
    delivery_address_id = serializers.IntegerField(required=False, allow_null=True)
    order_type = serializers.ChoiceField(choices=Order.OrderType.choices)
    special_instructions = serializers.CharField(required=False, default="")
    items = OrderItemCreateSerializer(many=True, min_length=1)

    @transaction.atomic
    def create(self, validated_data):
        user = self.context["request"].user
        items_data = validated_data.pop("items")

        # Create the order
        order = Order.objects.create(
            customer=user,
            restaurant_id=validated_data["restaurant_id"],
            delivery_address_id=validated_data.get("delivery_address_id"),
            order_type=validated_data["order_type"],
            special_instructions=validated_data.get("special_instructions", ""),
            delivery_fee=0,  # Will be set from restaurant settings
        )

        # Set delivery fee from restaurant
        if order.order_type == Order.OrderType.DELIVERY:
            order.delivery_fee = order.restaurant.delivery_fee

        # Create order items with snapshots
        for item_data in items_data:
            menu_item = MenuItem.objects.get(id=item_data["menu_item_id"])
            order_item = OrderItem.objects.create(
                order=order,
                menu_item=menu_item,
                item_name=menu_item.name,
                unit_price=menu_item.price,
                quantity=item_data["quantity"],
                notes=item_data.get("notes", ""),
                total_price=0,  # Will be calculated
            )

            # Create modifier snapshots
            modifier_adjustment = 0
            for mod_data in item_data.get("modifiers", []):
                modifier = ItemModifier.objects.get(id=mod_data["modifier_id"])
                OrderItemModifier.objects.create(
                    order_item=order_item,
                    item_modifier=modifier,
                    modifier_name=modifier.name,
                    group_name=modifier.group_name,
                    price_adjustment=modifier.price_adjustment,
                )
                modifier_adjustment += modifier.price_adjustment

            # Calculate item total
            order_item.total_price = (menu_item.price + modifier_adjustment) * item_data["quantity"]
            order_item.save(update_fields=["total_price"])

        # Calculate order totals
        order.calculate_totals()
        return order


class OrderStatusUpdateSerializer(serializers.Serializer):
    """For admin to update order status."""
    status = serializers.ChoiceField(choices=Order.Status.choices)
    estimated_delivery = serializers.DateTimeField(required=False, allow_null=True)

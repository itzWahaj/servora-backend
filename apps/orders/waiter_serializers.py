"""Waiter / ops dine-in order placement."""

from __future__ import annotations

import uuid
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.menu.models import ItemModifier, MenuItem
from apps.payments.models import Payment
from apps.restaurant.models import RestaurantTable
from apps.restaurant.walk_in import get_or_create_walk_in_customer

from .models import Order, OrderItem, OrderItemModifier
from .serializers import OrderItemCreateSerializer


class WaiterOrderCreateSerializer(serializers.Serializer):
    """
    Place a dine-in order for a walk-in guest.
    table_id is optional — omit / null for counter service with no table.
    """

    table_id = serializers.IntegerField(required=False, allow_null=True)
    guest_name = serializers.CharField(
        max_length=150, required=False, allow_blank=True, default=""
    )
    special_instructions = serializers.CharField(
        required=False, allow_blank=True, default=""
    )
    payment_method = serializers.ChoiceField(
        choices=Payment.Method.choices,
        required=False,
        default=Payment.Method.COD,
    )
    # True = paid at counter now; False = bill later (payment stays pending)
    settle_now = serializers.BooleanField(required=False, default=False)
    items = OrderItemCreateSerializer(many=True, min_length=1)

    def validate(self, attrs):
        restaurant = self.context["restaurant"]
        if not restaurant.is_active or not restaurant.is_accepting_orders:
            raise serializers.ValidationError(
                {"detail": "Restaurant is not accepting orders."}
            )

        table = None
        table_id = attrs.get("table_id")
        if table_id is not None:
            table = RestaurantTable.objects.filter(
                pk=table_id, restaurant=restaurant, is_active=True
            ).first()
            if table is None:
                raise serializers.ValidationError(
                    {"table_id": "Table not found or inactive."}
                )

        for item_data in attrs["items"]:
            try:
                menu_item = MenuItem.objects.select_related("category").get(
                    id=item_data["menu_item_id"]
                )
            except MenuItem.DoesNotExist:
                raise serializers.ValidationError(
                    {"items": f"Menu item {item_data['menu_item_id']} not found."}
                )
            if menu_item.category.restaurant_id != restaurant.id:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Menu item {menu_item.id} does not belong to "
                            f"this restaurant."
                        )
                    }
                )
            if not menu_item.is_available:
                raise serializers.ValidationError(
                    {"items": f"Menu item '{menu_item.name}' is unavailable."}
                )
            for mod_data in item_data.get("modifiers", []):
                try:
                    modifier = ItemModifier.objects.select_related("menu_item").get(
                        id=mod_data["modifier_id"]
                    )
                except ItemModifier.DoesNotExist:
                    raise serializers.ValidationError(
                        {"items": f"Modifier {mod_data['modifier_id']} not found."}
                    )
                if modifier.menu_item_id != menu_item.id:
                    raise serializers.ValidationError(
                        {
                            "items": (
                                f"Modifier {modifier.id} does not belong to "
                                f"menu item {menu_item.id}."
                            )
                        }
                    )

        attrs["_table"] = table
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        restaurant = self.context["restaurant"]
        staff_user = self.context["request"].user
        items_data = validated_data["items"]
        table = validated_data.get("_table")
        guest_name = (validated_data.get("guest_name") or "").strip()

        customer = get_or_create_walk_in_customer(restaurant)
        if guest_name:
            profile = getattr(customer, "customer_profile", None)
            if profile:
                # Keep walk-in identity but surface guest on this order via notes
                pass

        notes = validated_data.get("special_instructions") or ""
        if guest_name:
            prefix = f"Guest: {guest_name}"
            notes = f"{prefix}. {notes}".strip() if notes else prefix

        order = Order.objects.create(
            customer=customer,
            restaurant=restaurant,
            delivery_address=None,
            table=table,
            table_label=table.label if table else "",
            placed_by=staff_user,
            order_type=Order.OrderType.DINE_IN,
            special_instructions=notes,
            tip_amount=Decimal("0"),
            delivery_fee=Decimal("0"),
            status=Order.Status.CONFIRMED,
            confirmed_at=timezone.now(),
        )

        for item_data in items_data:
            menu_item = MenuItem.objects.get(id=item_data["menu_item_id"])
            order_item = OrderItem.objects.create(
                order=order,
                menu_item=menu_item,
                item_name=menu_item.name,
                unit_price=menu_item.price,
                quantity=item_data["quantity"],
                notes=item_data.get("notes", ""),
                total_price=0,
            )

            modifier_adjustment = Decimal("0")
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

            order_item.total_price = (
                menu_item.price + modifier_adjustment
            ) * item_data["quantity"]
            order_item.save(update_fields=["total_price"])

        method = validated_data.get("payment_method") or Payment.Method.COD
        settle_now = bool(validated_data.get("settle_now"))
        from apps.payments.models import get_payment_settings

        pay_settings = get_payment_settings(restaurant)
        till_ok = {Payment.Method.COD}
        if pay_settings.jazzcash_enabled:
            till_ok.add(Payment.Method.JAZZCASH)
        if pay_settings.easypaisa_enabled:
            till_ok.add(Payment.Method.EASYPAISA)
        if pay_settings.jazzcash_transfer_enabled:
            till_ok.add(Payment.Method.JAZZCASH_TRANSFER)
        if pay_settings.easypaisa_transfer_enabled:
            till_ok.add(Payment.Method.EASYPAISA_TRANSFER)
        if method not in till_ok:
            method = Payment.Method.COD
        order.calculate_totals(payment_method=method)

        prefix = "COD" if method == Payment.Method.COD else method.upper()[:12]
        Payment.objects.create(
            order=order,
            method=method,
            amount=order.total,
            transaction_id=f"{prefix}-{uuid.uuid4().hex[:8].upper()}",
            status=(
                Payment.Status.COMPLETED if settle_now else Payment.Status.PENDING
            ),
            paid_at=timezone.now() if settle_now else None,
            gateway_response={
                "message": (
                    "Dine-in paid at till"
                    if settle_now
                    else "Dine-in — bill open, pay after eating"
                ),
                "payment_method": method,
                "settle_now": settle_now,
                "bill_open": not settle_now,
            },
        )
        return order

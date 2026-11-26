from django.db import transaction
from rest_framework import serializers

from apps.menu.models import MenuItem, ItemModifier
from apps.payments.media import absolute_file_url
from .models import Order, OrderItem, OrderItemModifier, OrderRating


def _payment_fields(serializer, obj):
    payment = getattr(obj, "payment", None)
    if not payment:
        return {
            "payment_id": None,
            "payment_method": None,
            "payment_status": None,
            "payment_transaction_id": None,
            "payment_proof_url": None,
        }
    request = serializer.context.get("request")
    return {
        "payment_id": payment.id,
        "payment_method": payment.method,
        "payment_status": payment.status,
        "payment_transaction_id": payment.transaction_id or None,
        "payment_proof_url": absolute_file_url(payment.proof_image, request),
    }


def _rider_payload(obj):
    rider = getattr(obj, "rider", None)
    if not rider:
        return None
    name = ""
    staff = getattr(rider, "staff_profile", None)
    if staff and staff.full_name:
        name = staff.full_name
    else:
        customer = getattr(rider, "customer_profile", None)
        if customer and customer.full_name:
            name = customer.full_name
        else:
            name = rider.email
    return {
        "id": rider.id,
        "name": name,
        "full_name": name,
        "phone": rider.phone or "",
        "latitude": obj.rider_latitude,
        "longitude": obj.rider_longitude,
        "location_updated_at": obj.rider_location_updated_at,
    }


class OrderItemModifierSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItemModifier
        fields = ("id", "item_modifier", "modifier_name", "group_name", "price_adjustment")
        read_only_fields = ("modifier_name", "group_name", "price_adjustment")


class OrderItemSerializer(serializers.ModelSerializer):
    modifiers = OrderItemModifierSerializer(many=True, read_only=True)
    menu_item_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = OrderItem
        fields = (
            "id", "menu_item", "menu_item_id", "item_name", "unit_price",
            "quantity", "total_price", "notes", "modifiers",
        )
        read_only_fields = ("item_name", "unit_price", "total_price")


class OrderCustomerNestedSerializer(serializers.Serializer):
    """Compact customer payload for admin Kanban / mobile receipts."""

    id = serializers.IntegerField()
    name = serializers.SerializerMethodField()
    phone = serializers.CharField(allow_null=True)
    email = serializers.EmailField()

    def get_name(self, obj):
        profile = getattr(obj, "customer_profile", None)
        if profile and profile.full_name:
            return profile.full_name
        staff = getattr(obj, "staff_profile", None)
        if staff and staff.full_name:
            return staff.full_name
        return obj.email


class OrderAddressNestedSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    label = serializers.CharField()
    address_line_1 = serializers.CharField()
    address_line_2 = serializers.CharField(allow_blank=True)
    city = serializers.CharField()
    latitude = serializers.DecimalField(
        max_digits=9, decimal_places=6, allow_null=True, required=False
    )
    longitude = serializers.DecimalField(
        max_digits=9, decimal_places=6, allow_null=True, required=False
    )


class OrderSerializer(serializers.ModelSerializer):
    """Full order serializer with nested items, customer, and address."""

    items = OrderItemSerializer(many=True, read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    customer = OrderCustomerNestedSerializer(read_only=True)
    delivery_address = OrderAddressNestedSerializer(read_only=True)
    restaurant_id = serializers.IntegerField(read_only=True)
    restaurant_name = serializers.CharField(source="restaurant.name", read_only=True)
    table_id = serializers.IntegerField(read_only=True, allow_null=True)
    placed_by_id = serializers.IntegerField(read_only=True, allow_null=True)
    placed_by_name = serializers.SerializerMethodField()
    payment_id = serializers.SerializerMethodField()
    payment_method = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()
    payment_transaction_id = serializers.SerializerMethodField()
    payment_proof_url = serializers.SerializerMethodField()
    rating = serializers.SerializerMethodField()
    rider = serializers.SerializerMethodField()
    rider_name = serializers.SerializerMethodField()
    rider_phone = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = (
            "id", "order_number", "customer", "restaurant", "restaurant_id",
            "restaurant_name", "delivery_address", "table_id", "table_label",
            "placed_by_id", "placed_by_name", "status", "status_display",
            "order_type", "subtotal", "delivery_fee", "tax_amount",
            "discount_amount", "tip_amount", "total", "voucher_code",
            "special_instructions",
            "loyalty_points_awarded", "estimated_delivery", "placed_at",
            "confirmed_at", "preparing_at", "ready_at", "delivered_at",
            "cancelled_at", "items", "payment_id", "payment_method",
            "payment_status", "payment_transaction_id", "payment_proof_url",
            "rating", "rider", "rider_name", "rider_phone",
            "rider_latitude", "rider_longitude", "rider_location_updated_at",
        )
        read_only_fields = (
            "id", "order_number", "customer", "table_id", "table_label",
            "placed_by_id", "placed_by_name", "subtotal", "tax_amount",
            "discount_amount", "voucher_code", "total",
            "loyalty_points_awarded", "placed_at", "confirmed_at",
            "preparing_at", "ready_at", "delivered_at", "cancelled_at",
            "rider", "rider_name", "rider_phone",
            "rider_latitude", "rider_longitude", "rider_location_updated_at",
        )

    def get_placed_by_name(self, obj):
        staff = obj.placed_by
        if not staff:
            return None
        profile = getattr(staff, "staff_profile", None)
        if profile and profile.full_name:
            return profile.full_name
        return staff.email

    def get_payment_id(self, obj):
        return _payment_fields(self, obj)["payment_id"]

    def get_payment_method(self, obj):
        return _payment_fields(self, obj)["payment_method"]

    def get_payment_status(self, obj):
        return _payment_fields(self, obj)["payment_status"]

    def get_payment_transaction_id(self, obj):
        return _payment_fields(self, obj)["payment_transaction_id"]

    def get_payment_proof_url(self, obj):
        return _payment_fields(self, obj)["payment_proof_url"]

    def get_rating(self, obj):
        rating = getattr(obj, "rating", None)
        if not rating:
            return None
        return {"score": rating.score, "comment": rating.comment}

    def get_rider(self, obj):
        return _rider_payload(obj)

    def get_rider_name(self, obj):
        payload = _rider_payload(obj)
        return payload["name"] if payload else None

    def get_rider_phone(self, obj):
        payload = _rider_payload(obj)
        return payload["phone"] if payload else None


class OrderListSerializer(serializers.ModelSerializer):
    """List serializer with enough nested data for admin + mobile history."""

    status_display = serializers.CharField(source="get_status_display", read_only=True)
    items_count = serializers.IntegerField(source="items.count", read_only=True)
    items = OrderItemSerializer(many=True, read_only=True)
    customer = OrderCustomerNestedSerializer(read_only=True)
    delivery_address = OrderAddressNestedSerializer(read_only=True)
    restaurant_id = serializers.IntegerField(read_only=True)
    restaurant_name = serializers.CharField(source="restaurant.name", read_only=True)
    table_id = serializers.IntegerField(read_only=True, allow_null=True)
    placed_by_id = serializers.IntegerField(read_only=True, allow_null=True)
    placed_by_name = serializers.SerializerMethodField()
    payment_id = serializers.SerializerMethodField()
    payment_method = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()
    payment_transaction_id = serializers.SerializerMethodField()
    payment_proof_url = serializers.SerializerMethodField()
    rating = serializers.SerializerMethodField()
    rider = serializers.SerializerMethodField()
    rider_name = serializers.SerializerMethodField()
    rider_phone = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = (
            "id", "order_number", "status", "status_display",
            "order_type", "total", "subtotal", "delivery_fee", "tax_amount",
            "discount_amount", "tip_amount", "voucher_code", "placed_at",
            "estimated_delivery",
            "items_count", "items", "customer", "delivery_address",
            "restaurant_id", "restaurant_name",
            "table_id", "table_label", "placed_by_id", "placed_by_name",
            "payment_id", "payment_method", "payment_status",
            "payment_transaction_id", "payment_proof_url", "rating",
            "loyalty_points_awarded",
            "rider", "rider_name", "rider_phone",
            "rider_latitude", "rider_longitude", "rider_location_updated_at",
        )

    def get_placed_by_name(self, obj):
        staff = obj.placed_by
        if not staff:
            return None
        profile = getattr(staff, "staff_profile", None)
        if profile and profile.full_name:
            return profile.full_name
        return staff.email

    def get_payment_id(self, obj):
        return _payment_fields(self, obj)["payment_id"]

    def get_payment_method(self, obj):
        return _payment_fields(self, obj)["payment_method"]

    def get_payment_status(self, obj):
        return _payment_fields(self, obj)["payment_status"]

    def get_payment_transaction_id(self, obj):
        return _payment_fields(self, obj)["payment_transaction_id"]

    def get_payment_proof_url(self, obj):
        return _payment_fields(self, obj)["payment_proof_url"]

    def get_rating(self, obj):
        rating = getattr(obj, "rating", None)
        if not rating:
            return None
        return {"score": rating.score, "comment": rating.comment}

    def get_rider(self, obj):
        return _rider_payload(obj)

    def get_rider_name(self, obj):
        payload = _rider_payload(obj)
        return payload["name"] if payload else None

    def get_rider_phone(self, obj):
        payload = _rider_payload(obj)
        return payload["phone"] if payload else None


# --- Order creation (from cart) ---

class OrderItemModifierCreateSerializer(serializers.Serializer):
    """Used when creating an order — references modifier by ID."""
    modifier_id = serializers.IntegerField()


class OrderItemCreateSerializer(serializers.Serializer):
    """Used when creating an order — references menu item by ID."""
    menu_item_id = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1, default=1)
    # allow_blank: clients often send "" for unused notes
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    modifiers = OrderItemModifierCreateSerializer(many=True, required=False, default=[])
    # Optional loyalty reward — item is free; points deducted at order create.
    loyalty_reward_id = serializers.IntegerField(required=False, allow_null=True)


class OrderCreateSerializer(serializers.Serializer):
    """
    Creates an order from cart data.
    Snapshots all prices at creation time.
    """

    restaurant_id = serializers.IntegerField()
    delivery_address_id = serializers.IntegerField(required=False, allow_null=True)
    order_type = serializers.ChoiceField(choices=Order.OrderType.choices)
    special_instructions = serializers.CharField(
        required=False, allow_blank=True, default=""
    )
    tip_amount = serializers.DecimalField(
        max_digits=8, decimal_places=2, required=False, default=0
    )
    voucher_code = serializers.CharField(
        required=False, allow_blank=True, default=""
    )
    items = OrderItemCreateSerializer(many=True, min_length=1)

    def validate(self, attrs):
        from apps.accounts.tenancy import ensure_customer_membership
        from apps.restaurant.models import Restaurant

        restaurant_id = attrs["restaurant_id"]
        try:
            restaurant = Restaurant.objects.get(pk=restaurant_id, is_active=True)
        except Restaurant.DoesNotExist:
            raise serializers.ValidationError(
                {"restaurant_id": "Restaurant not found or inactive."}
            )
        if not restaurant.is_accepting_orders:
            raise serializers.ValidationError(
                {"restaurant_id": "Restaurant is not accepting orders."}
            )

        from apps.accounts.models import CustomerProfile, LoyaltyReward

        reward_points_needed = 0

        for item_data in attrs["items"]:
            try:
                menu_item = MenuItem.objects.select_related("category").get(
                    id=item_data["menu_item_id"]
                )
            except MenuItem.DoesNotExist:
                raise serializers.ValidationError(
                    {"items": f"Menu item {item_data['menu_item_id']} not found."}
                )
            if menu_item.category.restaurant_id != restaurant_id:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Menu item {menu_item.id} does not belong to "
                            f"restaurant {restaurant_id}."
                        )
                    }
                )

            reward_id = item_data.get("loyalty_reward_id")
            if reward_id:
                if item_data.get("quantity", 1) != 1:
                    raise serializers.ValidationError(
                        {"items": "Reward items must have quantity 1."}
                    )
                if item_data.get("modifiers"):
                    raise serializers.ValidationError(
                        {"items": "Reward items cannot include modifiers."}
                    )
                reward = (
                    LoyaltyReward.objects.select_related("menu_item")
                    .filter(
                        pk=reward_id,
                        restaurant_id=restaurant_id,
                        is_active=True,
                    )
                    .first()
                )
                if not reward:
                    raise serializers.ValidationError(
                        {"items": f"Reward {reward_id} not found."}
                    )
                if reward.menu_item_id != menu_item.id:
                    raise serializers.ValidationError(
                        {
                            "items": (
                                f"Reward {reward.id} is not linked to "
                                f"menu item {menu_item.id}."
                            )
                        }
                    )
                item_data["_loyalty_reward"] = reward
                reward_points_needed += reward.points_cost
            else:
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

        if reward_points_needed > 0:
            profile, _ = CustomerProfile.objects.get_or_create(
                user=self.context["request"].user,
                defaults={
                    "full_name": self.context["request"].user.email.split("@")[0]
                },
            )
            if profile.loyalty_points < reward_points_needed:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Not enough points. Need {reward_points_needed}, "
                            f"you have {profile.loyalty_points}."
                        )
                    }
                )
            attrs["_reward_points_needed"] = reward_points_needed

        attrs["_restaurant"] = restaurant
        user = self.context["request"].user
        ensure_customer_membership(user, restaurant)
        if not (getattr(user, "phone", None) or "").strip():
            raise serializers.ValidationError(
                {
                    "phone": (
                        "Add a phone number to your account before placing an order."
                    )
                }
            )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        from django.db.models import F

        from apps.accounts.models import CustomerProfile, LoyaltyRedemption
        from apps.restaurant.models import Voucher
        from apps.restaurant.vouchers import validate_voucher_for_subtotal

        user = self.context["request"].user
        items_data = validated_data.pop("items")
        tip_amount = validated_data.get("tip_amount") or 0
        restaurant = validated_data.pop("_restaurant")
        reward_points_needed = int(validated_data.pop("_reward_points_needed", 0) or 0)
        raw_voucher = (validated_data.get("voucher_code") or "").strip()

        order = Order.objects.create(
            customer=user,
            restaurant=restaurant,
            delivery_address_id=validated_data.get("delivery_address_id"),
            order_type=validated_data["order_type"],
            special_instructions=validated_data.get("special_instructions", ""),
            tip_amount=tip_amount,
            delivery_fee=0,
        )

        if order.order_type == Order.OrderType.DELIVERY:
            order.delivery_fee = order.restaurant.delivery_fee
        else:
            order.tip_amount = 0

        redeemed_rewards = []

        for item_data in items_data:
            menu_item = MenuItem.objects.get(id=item_data["menu_item_id"])
            reward = item_data.get("_loyalty_reward")
            is_reward = reward is not None
            notes = (item_data.get("notes") or "").strip()
            if is_reward:
                reward_note = f"Loyalty reward: {reward.title}"
                notes = f"{notes} · {reward_note}".strip(" ·") if notes else reward_note

            order_item = OrderItem.objects.create(
                order=order,
                menu_item=menu_item,
                item_name=menu_item.name,
                # Reward lines are free — points cover the meal at place-order time.
                unit_price=0 if is_reward else menu_item.price,
                quantity=item_data["quantity"],
                notes=notes,
                total_price=0,
            )

            modifier_adjustment = 0
            if not is_reward:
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

            if is_reward:
                order_item.total_price = 0
            else:
                order_item.total_price = (
                    menu_item.price + modifier_adjustment
                ) * item_data["quantity"]
            order_item.save(update_fields=["total_price"])

            if is_reward:
                redeemed_rewards.append(reward)

        # Apply voucher against item subtotal (before tax / fees)
        if raw_voucher:
            provisional_subtotal = sum(
                item.total_price for item in order.items.all()
            )
            voucher, discount = validate_voucher_for_subtotal(
                restaurant_id=restaurant.id,
                code=raw_voucher,
                subtotal=provisional_subtotal,
                user=user,
            )
            order.discount_amount = discount
            order.voucher_code = voucher.code
            order.save(update_fields=["discount_amount", "voucher_code"])

            Voucher.objects.filter(pk=voucher.pk).update(
                uses_count=F("uses_count") + 1
            )

        # Deduct loyalty points only now that the order exists.
        if redeemed_rewards:
            profile, _ = CustomerProfile.objects.get_or_create(
                user=user,
                defaults={"full_name": user.email.split("@")[0]},
            )
            profile = CustomerProfile.objects.select_for_update().get(pk=profile.pk)
            points_to_spend = sum(r.points_cost for r in redeemed_rewards)
            if profile.loyalty_points < points_to_spend:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Not enough points. Need {points_to_spend}, "
                            f"you have {profile.loyalty_points}."
                        )
                    }
                )
            profile.loyalty_points = F("loyalty_points") - points_to_spend
            profile.save(update_fields=["loyalty_points"])
            for reward in redeemed_rewards:
                LoyaltyRedemption.objects.create(
                    user=user,
                    reward=reward,
                    restaurant=restaurant,
                    points_spent=reward.points_cost,
                    order=order,
                )

        order.calculate_totals()
        return order


class OrderStatusUpdateSerializer(serializers.Serializer):
    """For admin to update order status."""
    status = serializers.ChoiceField(choices=Order.Status.choices)
    estimated_delivery = serializers.DateTimeField(required=False, allow_null=True)
    rider_id = serializers.IntegerField(required=False, allow_null=True)


class OrderAssignRiderSerializer(serializers.Serializer):
    rider_id = serializers.IntegerField()


class RiderLocationSerializer(serializers.Serializer):
    latitude = serializers.DecimalField(max_digits=9, decimal_places=6)
    longitude = serializers.DecimalField(max_digits=9, decimal_places=6)


class OrderRatingSerializer(serializers.Serializer):
    score = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(required=False, allow_blank=True, default="")

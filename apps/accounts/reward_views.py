"""Customer loyalty reward catalog + redeem."""

from __future__ import annotations

from django.db import transaction
from django.db.models import F
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.permissions import IsRestaurantOps, attach_restaurant_context
from apps.accounts.tenancy import OPS_ROLES, resolve_restaurant
from apps.orders.models import Order, OrderItem

from .models import CustomerProfile, LoyaltyRedemption, LoyaltyReward
from .reward_serializers import (
    LoyaltyRewardSerializer,
    LoyaltyRewardWriteSerializer,
)


def _restaurant_id_from_request(request):
    raw = request.META.get("HTTP_X_RESTAURANT_ID") or request.headers.get(
        "X-Restaurant-Id"
    )
    if raw not in (None, "", 0, "0"):
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None
    body = getattr(request, "data", {}) or {}
    raw = body.get("restaurant_id")
    if raw not in (None, "", 0, "0"):
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None
    try:
        restaurant, _ = resolve_restaurant(request)
        return restaurant.id
    except Exception:
        return None


class LoyaltyRewardViewSet(viewsets.ViewSet):
    """
    Customer:
      GET  /api/accounts/rewards/
      POST /api/accounts/rewards/{id}/redeem/
    """

    permission_classes = [permissions.IsAuthenticated]

    def list(self, request):
        restaurant_id = _restaurant_id_from_request(request)
        if not restaurant_id:
            return Response(
                {"detail": "restaurant_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        qs = LoyaltyReward.objects.filter(
            restaurant_id=restaurant_id, is_active=True
        ).select_related("menu_item")
        return Response(LoyaltyRewardSerializer(qs, many=True).data)

    @action(detail=True, methods=["post"])
    def redeem(self, request, pk=None):
        restaurant_id = _restaurant_id_from_request(request)
        if not restaurant_id:
            return Response(
                {"detail": "restaurant_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reward = (
            LoyaltyReward.objects.select_related("menu_item", "menu_item__category")
            .filter(pk=pk, restaurant_id=restaurant_id, is_active=True)
            .first()
        )
        if not reward:
            return Response(
                {"detail": "Reward not found."}, status=status.HTTP_404_NOT_FOUND
            )

        profile, _ = CustomerProfile.objects.get_or_create(
            user=request.user,
            defaults={"full_name": request.user.email.split("@")[0]},
        )

        if profile.loyalty_points < reward.points_cost:
            return Response(
                {
                    "detail": (
                        f"Not enough points. Need {reward.points_cost}, "
                        f"you have {profile.loyalty_points}."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            profile = CustomerProfile.objects.select_for_update().get(pk=profile.pk)
            if profile.loyalty_points < reward.points_cost:
                return Response(
                    {"detail": "Not enough points."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            order = None
            if reward.menu_item_id:
                menu_item = reward.menu_item
                if (
                    not menu_item
                    or not menu_item.is_available
                    or menu_item.category.restaurant_id != restaurant_id
                ):
                    return Response(
                        {"detail": "Linked menu item is unavailable."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                order = Order.objects.create(
                    customer=request.user,
                    restaurant_id=restaurant_id,
                    order_type=Order.OrderType.PICKUP,
                    special_instructions=f"Rewards redemption: {reward.title}",
                    discount_amount=menu_item.price,
                    delivery_fee=0,
                    tip_amount=0,
                )
                OrderItem.objects.create(
                    order=order,
                    menu_item=menu_item,
                    item_name=menu_item.name,
                    unit_price=menu_item.price,
                    quantity=1,
                    total_price=menu_item.price,
                    notes="Loyalty reward",
                )
                order.calculate_totals(payment_method="cod")
                order.discount_amount = order.subtotal + order.tax_amount
                order.total = 0
                order.save(update_fields=["discount_amount", "total"])
                order.update_status(Order.Status.CONFIRMED)

            profile.loyalty_points = F("loyalty_points") - reward.points_cost
            profile.save(update_fields=["loyalty_points"])
            profile.refresh_from_db(fields=["loyalty_points"])

            redemption = LoyaltyRedemption.objects.create(
                user=request.user,
                reward=reward,
                restaurant_id=restaurant_id,
                points_spent=reward.points_cost,
                order=order,
            )

        return Response(
            {
                "id": redemption.id,
                "points_spent": redemption.points_spent,
                "loyalty_points": profile.loyalty_points,
                "reward": LoyaltyRewardSerializer(reward).data,
                "order_id": order.id if order else None,
                "order_number": order.order_number if order else None,
                "message": (
                    f"Redeemed! Your free {reward.title} is confirmed for pickup."
                    if order
                    else f"Redeemed {reward.title}. Show this in-store to claim."
                ),
            },
            status=status.HTTP_201_CREATED,
        )


class RestaurantLoyaltyRewardViewSet(viewsets.ViewSet):
    """
    Owner/admin CRUD:
      GET/POST /api/restaurant/rewards/
      PATCH/DELETE /api/restaurant/rewards/{id}/
    """

    permission_classes = [IsRestaurantOps]

    def list(self, request):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        qs = LoyaltyReward.objects.filter(restaurant=restaurant).select_related(
            "menu_item"
        )
        return Response(LoyaltyRewardSerializer(qs, many=True).data)

    def create(self, request):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        ser = LoyaltyRewardWriteSerializer(
            data=request.data, context={"creating": True, "restaurant": restaurant}
        )
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        reward = LoyaltyReward.objects.create(
            restaurant=restaurant,
            menu_item=data.get("menu_item"),
            title=data["title"],
            description=data.get("description", ""),
            points_cost=data["points_cost"],
            image_url=data.get("image_url", ""),
            is_active=data.get("is_active", True),
            sort_order=data.get("sort_order", 0),
        )
        return Response(
            LoyaltyRewardSerializer(reward).data, status=status.HTTP_201_CREATED
        )

    def partial_update(self, request, pk=None):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        reward = LoyaltyReward.objects.filter(pk=pk, restaurant=restaurant).first()
        if not reward:
            return Response(status=status.HTTP_404_NOT_FOUND)
        ser = LoyaltyRewardWriteSerializer(
            data=request.data,
            partial=True,
            instance=reward,
            context={"creating": False, "restaurant": restaurant},
        )
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        for field in (
            "title",
            "description",
            "points_cost",
            "image_url",
            "is_active",
            "sort_order",
            "menu_item",
        ):
            if field in data:
                setattr(reward, field, data[field])
        reward.save()
        return Response(LoyaltyRewardSerializer(reward).data)

    def destroy(self, request, pk=None):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        reward = LoyaltyReward.objects.filter(pk=pk, restaurant=restaurant).first()
        if not reward:
            return Response(status=status.HTTP_404_NOT_FOUND)
        reward.is_active = False
        reward.save(update_fields=["is_active", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)

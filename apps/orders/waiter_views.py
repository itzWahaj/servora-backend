"""Waiter POS: place dine-in orders."""

from __future__ import annotations

from rest_framework import status, viewsets
from rest_framework.response import Response

from apps.accounts.permissions import IsRestaurantStaff, attach_restaurant_context
from apps.accounts.tenancy import WAITER_ROLES

from .models import Order
from .serializers import OrderSerializer
from .services import broadcast_order_event
from .waiter_serializers import WaiterOrderCreateSerializer


class WaiterOrderViewSet(viewsets.ViewSet):
    """POST /api/orders/waiter/ — place dine-in order (waiter/owner/admin)."""

    permission_classes = [IsRestaurantStaff]

    def create(self, request):
        restaurant, _ = attach_restaurant_context(
            request, required_roles=WAITER_ROLES
        )
        ser = WaiterOrderCreateSerializer(
            data=request.data,
            context={"request": request, "restaurant": restaurant},
        )
        ser.is_valid(raise_exception=True)
        order = ser.save()
        order = (
            Order.objects.select_related(
                "restaurant",
                "customer",
                "customer__customer_profile",
                "customer__staff_profile",
                "delivery_address",
                "payment",
                "rating",
                "table",
                "placed_by",
                "placed_by__staff_profile",
            )
            .prefetch_related("items__modifiers")
            .get(pk=order.pk)
        )
        broadcast_order_event(order, "new_order")
        return Response(
            OrderSerializer(order, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

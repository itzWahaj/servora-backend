"""Waiter POS: place dine-in orders, list mine, adjust till payment."""

from __future__ import annotations

import uuid

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.permissions import IsRestaurantStaff, attach_restaurant_context
from apps.accounts.tenancy import WAITER_ROLES
from apps.payments.models import Payment

from .models import Order
from .serializers import OrderListSerializer, OrderSerializer
from .services import broadcast_order_event
from .waiter_serializers import WaiterOrderCreateSerializer


def _order_qs(restaurant):
    return Order.objects.select_related(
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
    ).prefetch_related("items__modifiers").filter(restaurant=restaurant)


def _load_order(restaurant, pk: int) -> Order:
    return get_object_or_404(
        _order_qs(restaurant),
        pk=pk,
        order_type=Order.OrderType.DINE_IN,
    )


class WaiterOrderViewSet(viewsets.ViewSet):
    """
    GET    /api/orders/waiter/ — this waiter's dine-in orders
    POST   /api/orders/waiter/ — place dine-in order
    PATCH  /api/orders/waiter/{id}/payment/ — settle / change till payment + tax
    """

    permission_classes = [IsRestaurantStaff]

    def list(self, request):
        restaurant, _ = attach_restaurant_context(
            request, required_roles=WAITER_ROLES
        )
        qs = (
            _order_qs(restaurant)
            .filter(
                order_type=Order.OrderType.DINE_IN,
                placed_by=request.user,
            )
            .order_by("-placed_at")[:80]
        )
        return Response(
            OrderListSerializer(qs, many=True, context={"request": request}).data
        )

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
        order = _load_order(restaurant, order.pk)
        broadcast_order_event(order, "new_order")
        return Response(
            OrderSerializer(order, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["patch"], url_path="payment")
    def payment(self, request, pk=None):
        restaurant, _ = attach_restaurant_context(
            request, required_roles=WAITER_ROLES
        )
        order = _load_order(restaurant, int(pk))
        if order.placed_by_id and order.placed_by_id != request.user.id:
            # Owners/admins may settle any dine-in; waiters only their own
            from apps.accounts.tenancy import OPS_ROLES, get_membership

            membership = get_membership(request.user, restaurant.id)
            if not membership or membership.role not in OPS_ROLES:
                return Response(
                    {"detail": "You can only settle orders you placed."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        method = (request.data.get("payment_method") or "").strip().lower()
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
            return Response(
                {
                    "payment_method": (
                        "That method is not enabled for this restaurant. "
                        f"Allowed: {', '.join(sorted(till_ok))}."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        order.calculate_totals(payment_method=method)

        try:
            payment = order.payment
        except Payment.DoesNotExist:
            payment = None

        prefix = "COD" if method == Payment.Method.COD else method.upper()[:12]
        if payment is None:
            Payment.objects.create(
                order=order,
                method=method,
                amount=order.total,
                transaction_id=f"{prefix}-{uuid.uuid4().hex[:8].upper()}",
                status=Payment.Status.COMPLETED,
                paid_at=timezone.now(),
                gateway_response={
                    "message": "Dine-in bill settled at till",
                    "payment_method": method,
                    "bill_open": False,
                },
            )
        else:
            payment.method = method
            payment.amount = order.total
            payment.status = Payment.Status.COMPLETED
            payment.paid_at = timezone.now()
            gateway = dict(payment.gateway_response or {})
            gateway.update(
                {
                    "message": "Dine-in bill settled at till",
                    "payment_method": method,
                    "bill_open": False,
                    "updated_at": timezone.now().isoformat(),
                }
            )
            payment.gateway_response = gateway
            payment.save(
                update_fields=[
                    "method",
                    "amount",
                    "status",
                    "paid_at",
                    "gateway_response",
                ]
            )

        order = _load_order(restaurant, order.pk)
        broadcast_order_event(order, "order_status_update")
        return Response(OrderSerializer(order, context={"request": request}).data)

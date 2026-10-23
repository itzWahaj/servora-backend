from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

from .models import Order, OrderRating
from .serializers import (
    OrderSerializer,
    OrderListSerializer,
    OrderCreateSerializer,
    OrderStatusUpdateSerializer,
    OrderRatingSerializer,
)


class IsOwnerOrAdmin(permissions.BasePermission):
    """Customers see their own orders; admin sees all."""

    def has_object_permission(self, request, view, obj):
        if request.user.role == "admin":
            return True
        return obj.customer == request.user


class OrderViewSet(viewsets.ModelViewSet):
    """
    Customers: create orders, view own order history.
    Admin: view all orders, update status.
    """

    permission_classes = [permissions.IsAuthenticated, IsOwnerOrAdmin]

    def get_queryset(self):
        qs = Order.objects.select_related(
            "restaurant",
            "customer",
            "customer__customer_profile",
            "customer__staff_profile",
            "delivery_address",
            "payment",
            "rating",
        )
        qs = qs.prefetch_related("items__modifiers")

        if self.request.user.role == "admin":
            # Admin can filter by status
            status_filter = self.request.query_params.get("status")
            if status_filter:
                qs = qs.filter(status=status_filter)
            return qs
        return qs.filter(customer=self.request.user)

    def get_serializer_class(self):
        if self.action == "list":
            return OrderListSerializer
        if self.action == "create":
            return OrderCreateSerializer
        return OrderSerializer

    def create(self, request, *args, **kwargs):
        """Create order and return the full OrderSerializer payload (not create input)."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = serializer.save()
        self._broadcast_order_event(order, "new_order")
        # Re-fetch with relations for nested customer / address / payment
        order = self.get_queryset().get(pk=order.pk)
        return Response(
            OrderSerializer(order).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["patch"])
    def update_status(self, request, pk=None):
        """Admin endpoint to update order status and broadcast via WebSocket."""
        order = self.get_object()
        serializer = OrderStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        new_status = serializer.validated_data["status"]
        estimated = serializer.validated_data.get("estimated_delivery")

        order.update_status(new_status)
        if estimated:
            order.estimated_delivery = estimated
            order.save(update_fields=["estimated_delivery"])

        # Broadcast to both admin and customer
        self._broadcast_order_event(order, "order_status_update")

        return Response(OrderSerializer(order).data)

    @action(detail=False, methods=["get"])
    def active(self, request):
        """Get currently active (non-delivered, non-cancelled) orders."""
        active_statuses = [
            Order.Status.PENDING,
            Order.Status.CONFIRMED,
            Order.Status.PREPARING,
            Order.Status.READY,
            Order.Status.OUT_FOR_DELIVERY,
        ]
        qs = self.get_queryset().filter(status__in=active_statuses)
        serializer = OrderListSerializer(qs, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def rate(self, request, pk=None):
        """Customer rates a delivered / cancelled-closed order (once)."""
        order = self.get_object()
        if order.customer_id != request.user.id and request.user.role != "admin":
            return Response(
                {"detail": "Not allowed."}, status=status.HTTP_403_FORBIDDEN
            )
        if order.status != Order.Status.DELIVERED:
            return Response(
                {"detail": "Only delivered orders can be rated."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if hasattr(order, "rating"):
            return Response(
                {"detail": "Order already rated."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ser = OrderRatingSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        rating = OrderRating.objects.create(
            order=order,
            score=ser.validated_data["score"],
            comment=ser.validated_data.get("comment", ""),
        )
        return Response(
            {"score": rating.score, "comment": rating.comment},
            status=status.HTTP_201_CREATED,
        )

    def _broadcast_order_event(self, order, event_type):
        """Send order update to WebSocket channels."""
        channel_layer = get_channel_layer()
        order_data = OrderSerializer(order).data

        # Broadcast to restaurant admin group
        async_to_sync(channel_layer.group_send)(
            f"orders_restaurant_{order.restaurant_id}",
            {
                "type": "order.event",
                "event": event_type,
                "order": order_data,
            },
        )

        # Broadcast to customer's personal channel
        async_to_sync(channel_layer.group_send)(
            f"orders_customer_{order.customer_id}",
            {
                "type": "order.event",
                "event": event_type,
                "order": order_data,
            },
        )

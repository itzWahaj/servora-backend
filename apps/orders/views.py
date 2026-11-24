from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.permissions import IsOrderOwnerOrRestaurantStaff
from apps.accounts.tenancy import (
    KANBAN_ROLES,
    get_membership,
    is_platform_admin,
    resolve_restaurant,
)

from .models import Order, OrderRating
from .serializers import (
    OrderSerializer,
    OrderListSerializer,
    OrderCreateSerializer,
    OrderStatusUpdateSerializer,
    OrderRatingSerializer,
)
from .services import broadcast_order_event, maybe_cancel_stale_orders


class OrderViewSet(viewsets.ModelViewSet):
    """
    Customers: create orders, view own order history.
    Restaurant staff: view/update orders for their restaurant only.
    """

    permission_classes = [permissions.IsAuthenticated, IsOrderOwnerOrRestaurantStaff]

    def get_queryset(self):
        maybe_cancel_stale_orders()

        qs = Order.objects.select_related(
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
        qs = qs.prefetch_related("items__modifiers")

        user = self.request.user
        if is_platform_admin(user):
            return qs.none()

        from apps.accounts.tenancy import active_memberships

        staff_ms = active_memberships(user).filter(role__in=KANBAN_ROLES)
        if staff_ms.exists():
            restaurant, membership = resolve_restaurant(
                self.request, required_roles=KANBAN_ROLES
            )
            qs = qs.filter(restaurant_id=restaurant.id)
            status_filter = self.request.query_params.get("status")
            if status_filter:
                qs = qs.filter(status=status_filter)
            return qs

        return qs.filter(customer=user)

    def get_serializer_class(self):
        if self.action == "list":
            return OrderListSerializer
        if self.action == "create":
            return OrderCreateSerializer
        return OrderSerializer

    def create(self, request, *args, **kwargs):
        """Create order and return the full OrderSerializer payload (not create input)."""
        if is_platform_admin(request.user):
            return Response(
                {"detail": "Platform admins cannot place orders."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = serializer.save()
        self._broadcast_order_event(order, "new_order")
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
        return Response(
            OrderSerializer(order, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["patch"])
    def update_status(self, request, pk=None):
        """Staff endpoint to update order status and broadcast via WebSocket."""
        order = self.get_object()
        membership = get_membership(request.user, order.restaurant_id)
        if not membership or membership.role not in KANBAN_ROLES:
            return Response(
                {"detail": "Not allowed."}, status=status.HTTP_403_FORBIDDEN
            )

        serializer = OrderStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        new_status = serializer.validated_data["status"]
        estimated = serializer.validated_data.get("estimated_delivery")

        order.update_status(new_status)
        if estimated:
            order.estimated_delivery = estimated
            order.save(update_fields=["estimated_delivery"])

        broadcast_order_event(order, "order_status_update")

        return Response(
            OrderSerializer(order, context={"request": request}).data
        )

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
        serializer = OrderListSerializer(
            qs, many=True, context={"request": request}
        )
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def rate(self, request, pk=None):
        """Customer rates a delivered order (once)."""
        order = self.get_object()
        membership = get_membership(request.user, order.restaurant_id)
        is_staff = bool(membership and membership.role in KANBAN_ROLES)
        if order.customer_id != request.user.id and not is_staff:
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
        broadcast_order_event(order, event_type)

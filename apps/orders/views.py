from django.utils import timezone
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.models import RestaurantMembership, User
from apps.accounts.permissions import IsOrderOwnerOrRestaurantStaff
from apps.accounts.tenancy import (
    KANBAN_ROLES,
    OPS_ROLES,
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
    OrderAssignRiderSerializer,
    RiderLocationSerializer,
)
from .services import broadcast_order_event, maybe_cancel_stale_orders

_ORDER_SELECT = (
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
    "rider",
    "rider__staff_profile",
    "rider__customer_profile",
)


class OrderViewSet(viewsets.ModelViewSet):
    """
    Customers: create orders, view own order history.
    Restaurant staff: view/update orders for their restaurant only.
    """

    permission_classes = [permissions.IsAuthenticated, IsOrderOwnerOrRestaurantStaff]

    def get_queryset(self):
        maybe_cancel_stale_orders()

        qs = Order.objects.select_related(*_ORDER_SELECT)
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
            Order.objects.select_related(*_ORDER_SELECT)
            .prefetch_related("items__modifiers")
            .get(pk=order.pk)
        )
        return Response(
            OrderSerializer(order, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    def _assign_rider(self, order, rider_id):
        membership = RestaurantMembership.objects.filter(
            user_id=rider_id,
            restaurant_id=order.restaurant_id,
            role=RestaurantMembership.Role.DELIVERY,
            is_active=True,
        ).first()
        if not membership:
            return None, Response(
                {"detail": "Rider must be an active delivery member of this restaurant."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            rider = User.objects.get(pk=rider_id, is_active=True)
        except User.DoesNotExist:
            return None, Response(
                {"detail": "Rider not found."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        order.rider = rider
        order.save(update_fields=["rider"])
        return rider, None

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
        rider_id = serializer.validated_data.get("rider_id")

        if rider_id is not None:
            _, err = self._assign_rider(order, rider_id)
            if err:
                return err

        order.update_status(new_status)
        if estimated:
            order.estimated_delivery = estimated
            order.save(update_fields=["estimated_delivery"])

        broadcast_order_event(order, "order_status_update")

        order = (
            Order.objects.select_related(*_ORDER_SELECT)
            .prefetch_related("items__modifiers")
            .get(pk=order.pk)
        )
        return Response(
            OrderSerializer(order, context={"request": request}).data
        )

    @action(detail=True, methods=["post"])
    def assign_rider(self, request, pk=None):
        """Ops: assign a delivery staff member to this order."""
        order = self.get_object()
        membership = get_membership(request.user, order.restaurant_id)
        assign_roles = OPS_ROLES | {
            RestaurantMembership.Role.KITCHEN,
            RestaurantMembership.Role.WAITER,
            RestaurantMembership.Role.DELIVERY,
        }
        if not membership or membership.role not in assign_roles:
            return Response(
                {"detail": "Not allowed."}, status=status.HTTP_403_FORBIDDEN
            )
        # Delivery staff may only self-assign
        if (
            membership.role == RestaurantMembership.Role.DELIVERY
            and int(request.data.get("rider_id") or 0) != request.user.id
        ):
            return Response(
                {"detail": "Delivery staff can only self-assign."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = OrderAssignRiderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _, err = self._assign_rider(order, serializer.validated_data["rider_id"])
        if err:
            return err

        broadcast_order_event(order, "order_status_update")
        order = (
            Order.objects.select_related(*_ORDER_SELECT)
            .prefetch_related("items__modifiers")
            .get(pk=order.pk)
        )
        return Response(OrderSerializer(order, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def rider_location(self, request, pk=None):
        """Delivery staff: publish live GPS for an assigned order."""
        order = self.get_object()
        membership = get_membership(request.user, order.restaurant_id)
        is_ops = bool(membership and membership.role in OPS_ROLES)
        is_assigned_rider = order.rider_id == request.user.id
        is_delivery = bool(
            membership and membership.role == RestaurantMembership.Role.DELIVERY
        )
        if not (is_ops or (is_delivery and (is_assigned_rider or not order.rider_id))):
            return Response(
                {"detail": "Not allowed."}, status=status.HTTP_403_FORBIDDEN
            )

        serializer = RiderLocationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if not order.rider_id and is_delivery:
            order.rider = request.user

        order.rider_latitude = serializer.validated_data["latitude"]
        order.rider_longitude = serializer.validated_data["longitude"]
        order.rider_location_updated_at = timezone.now()
        order.save(
            update_fields=[
                "rider",
                "rider_latitude",
                "rider_longitude",
                "rider_location_updated_at",
            ]
        )

        broadcast_order_event(order, "rider_location_update")
        order = (
            Order.objects.select_related(*_ORDER_SELECT)
            .prefetch_related("items__modifiers")
            .get(pk=order.pk)
        )
        return Response(OrderSerializer(order, context={"request": request}).data)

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

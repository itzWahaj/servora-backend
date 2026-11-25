from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.permissions import IsAdminOrReadOnly, IsRestaurantOps
from apps.accounts.tenancy import (
    KANBAN_ROLES,
    OPS_ROLES,
    active_memberships,
    is_platform_admin,
    resolve_restaurant,
)

from .models import Restaurant
from .serializers import RestaurantSerializer, RestaurantPublicSerializer


class RestaurantViewSet(viewsets.ModelViewSet):
    """
    Public: read active restaurants.
    Restaurant owner/admin: update their own restaurant.
    Platform admin: no day-to-day ops here (use /api/platform/).
    """

    lookup_field = "slug"
    # Do not steal nested router paths (memberships / tables / vouchers).
    lookup_value_regex = r"(?!memberships\b|tables\b|vouchers\b|rewards\b)[^/]+"

    def get_permissions(self):
        if settings.DEBUG and self.action in (
            "list",
            "retrieve",
            "create",
            "update",
            "partial_update",
            "destroy",
            "toggle_orders",
            "payment_settings",
            "payment_methods",
        ):
            # Keep local DX, but still refuse platform-admin ops impersonation
            return [permissions.AllowAny()]
        if self.action in (
            "update",
            "partial_update",
            "destroy",
            "toggle_orders",
            "payment_settings",
        ):
            return [permissions.IsAuthenticated(), IsRestaurantOps()]
        if self.action == "create":
            # Restaurant creation is platform-only
            return [permissions.IsAuthenticated()]
        return [IsAdminOrReadOnly()]

    def get_queryset(self):
        user = self.request.user
        qs = Restaurant.objects.all()
        if is_platform_admin(user):
            return qs.none()  # platform uses /api/platform/restaurants/
        if user.is_authenticated:
            staff_ids = active_memberships(user).filter(
                role__in=KANBAN_ROLES
            ).values_list("restaurant_id", flat=True)
            # Staff see their restaurants; public list remains active tenants
            if self.action in (
                "update",
                "partial_update",
                "destroy",
                "toggle_orders",
                "payment_settings",
            ):
                return qs.filter(id__in=staff_ids)
            if self.action in ("list",) and self.request.query_params.get("mine") == "1":
                return qs.filter(id__in=staff_ids)
        if self.action in ("list", "retrieve", "payment_methods"):
            return qs.filter(is_active=True)
        return qs.none()

    def get_object(self):
        lookup = self.kwargs.get(self.lookup_field)
        if lookup and str(lookup).isdigit():
            obj = get_object_or_404(Restaurant, pk=int(lookup))
            self.check_object_permissions(self.request, obj)
            return obj
        return super().get_object()

    def get_serializer_class(self):
        user = self.request.user
        if user.is_authenticated and active_memberships(user).filter(
            role__in=OPS_ROLES
        ).exists():
            return RestaurantSerializer
        if settings.DEBUG:
            return RestaurantSerializer
        return RestaurantPublicSerializer

    def create(self, request, *args, **kwargs):
        return Response(
            {
                "detail": "Create restaurants via POST /api/platform/restaurants/ "
                "(platform admin only)."
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    def update(self, request, *args, **kwargs):
        restaurant, _ = resolve_restaurant(request, required_roles=OPS_ROLES)
        # Ensure URL target matches active restaurant
        obj = self.get_object()
        if obj.id != restaurant.id:
            return Response(
                {"detail": "You can only update your active restaurant."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    @action(detail=True, methods=["post"], permission_classes=[permissions.IsAuthenticated])
    def toggle_orders(self, request, slug=None):
        """Toggle whether the restaurant is accepting orders."""
        restaurant, _ = resolve_restaurant(request, required_roles=OPS_ROLES)
        obj = self.get_object()
        if obj.id != restaurant.id:
            return Response(
                {"detail": "You can only toggle your active restaurant."},
                status=status.HTTP_403_FORBIDDEN,
            )
        restaurant.is_accepting_orders = not restaurant.is_accepting_orders
        restaurant.save(update_fields=["is_accepting_orders"])
        return Response({"is_accepting_orders": restaurant.is_accepting_orders})

    @action(
        detail=True,
        methods=["get", "patch"],
        url_path="payment-settings",
        permission_classes=[permissions.IsAuthenticated],
    )
    def payment_settings(self, request, slug=None):
        """Get or update JazzCash / EasyPaisa credentials for this tenant."""
        from apps.payments.models import get_payment_settings
        from apps.payments.settings_serializers import (
            RestaurantPaymentSettingsSerializer,
            RestaurantPaymentSettingsUpdateSerializer,
        )

        restaurant, _ = resolve_restaurant(request, required_roles=OPS_ROLES)
        obj = self.get_object()
        if obj.id != restaurant.id:
            return Response(
                {"detail": "You can only manage payments for your active restaurant."},
                status=status.HTTP_403_FORBIDDEN,
            )
        pay = get_payment_settings(restaurant)
        if request.method == "GET":
            return Response(RestaurantPaymentSettingsSerializer(pay).data)

        ser = RestaurantPaymentSettingsUpdateSerializer(
            data=request.data, partial=True
        )
        ser.is_valid(raise_exception=True)
        pay = ser.apply(pay)
        return Response(RestaurantPaymentSettingsSerializer(pay).data)

    @action(detail=True, methods=["get"], url_path="payment-methods")
    def payment_methods(self, request, slug=None):
        """Public list of checkout methods available for this tenant."""
        from apps.payments.models import Payment, get_payment_settings

        restaurant = self.get_object()
        pay = get_payment_settings(restaurant)
        # Till / waiter: admin "enabled" toggles (Cash always on)
        till = [Payment.Method.COD]
        if pay.jazzcash_enabled:
            till.append(Payment.Method.JAZZCASH)
        if pay.easypaisa_enabled:
            till.append(Payment.Method.EASYPAISA)
        if pay.jazzcash_transfer_enabled:
            till.append(Payment.Method.JAZZCASH_TRANSFER)
        if pay.easypaisa_transfer_enabled:
            till.append(Payment.Method.EASYPAISA_TRANSFER)
        return Response(
            {
                "methods": pay.available_methods(),
                "till_methods": till,
                "details": pay.method_details_map(),
            }
        )

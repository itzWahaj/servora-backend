from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.accounts.permissions import IsAdminOrReadOnly, IsRestaurantOps
from apps.accounts.tenancy import (
    KANBAN_ROLES,
    OPS_ROLES,
    active_memberships,
    is_platform_admin,
    resolve_restaurant,
)

from .apk_upload import save_android_apk
from .models import Restaurant
from .serializers import RestaurantSerializer, RestaurantPublicSerializer


class RestaurantViewSet(viewsets.ModelViewSet):
    """
    Public: read active restaurants.
    Restaurant owner/admin: update their own restaurant.
    Platform admin: no day-to-day ops here (use /api/platform/).
    """

    lookup_field = "slug"
    lookup_value_regex = r"[^/]+"

    def get_permissions(self):
        if settings.DEBUG and self.action in (
            "list",
            "retrieve",
            "create",
            "update",
            "partial_update",
            "destroy",
            "toggle_orders",
            "android_apk",
        ):
            # Keep local DX, but still refuse platform-admin ops impersonation
            return [permissions.AllowAny()]
        if self.action in (
            "update",
            "partial_update",
            "destroy",
            "toggle_orders",
            "android_apk",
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
                "android_apk",
            ):
                return qs.filter(id__in=staff_ids)
            if self.action in ("list",) and self.request.query_params.get("mine") == "1":
                return qs.filter(id__in=staff_ids)
        if self.action in ("list", "retrieve"):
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
        methods=["post"],
        url_path="android-apk",
        parser_classes=[MultiPartParser, FormParser, JSONParser],
        permission_classes=[permissions.IsAuthenticated],
    )
    def android_apk(self, request, slug=None):
        """
        Upload an APK or set android_apk_url / version / package for this tenant.
        Multipart: file (+ optional version, package_name)
        JSON: { apk_url?, android_app_version?, android_package_name? }
        """
        restaurant, _ = resolve_restaurant(request, required_roles=OPS_ROLES)
        obj = self.get_object()
        if obj.id != restaurant.id:
            return Response(
                {"detail": "You can only manage the APK for your active restaurant."},
                status=status.HTTP_403_FORBIDDEN,
            )
        upload = request.FILES.get("file") or request.FILES.get("apk")
        apk_url = request.data.get("apk_url")
        if apk_url is None:
            apk_url = request.data.get("android_apk_url")
        version = request.data.get("version")
        if version is None:
            version = request.data.get("android_app_version")
        package_name = request.data.get("package_name")
        if package_name is None:
            package_name = request.data.get("android_package_name")
        return save_android_apk(
            request,
            restaurant,
            upload=upload,
            apk_url=apk_url if upload is None else None,
            version=version,
            package_name=package_name,
        )

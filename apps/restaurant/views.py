from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Restaurant
from .serializers import RestaurantSerializer, RestaurantPublicSerializer


class IsAdminOrReadOnly(permissions.BasePermission):
    """Allow read access to anyone, write access to admin users only."""

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return request.user.is_authenticated and getattr(request.user, "role", None) == "admin"


class RestaurantViewSet(viewsets.ModelViewSet):
    """
    Admin: full CRUD.
    Customers: read-only with public serializer.
    """

    queryset = Restaurant.objects.all()
    lookup_field = "slug"
    # Also allow numeric pk for admin clients that only have the id
    lookup_value_regex = r"[^/]+"

    def get_permissions(self):
        if settings.DEBUG:
            return [permissions.AllowAny()]
        return [IsAdminOrReadOnly()]

    def get_object(self):
        lookup = self.kwargs.get(self.lookup_field)
        # Support PATCH /restaurant/1/ as well as /restaurant/foodies-lounge/
        if lookup and str(lookup).isdigit():
            obj = get_object_or_404(Restaurant, pk=int(lookup))
            self.check_object_permissions(self.request, obj)
            return obj
        return super().get_object()

    def get_serializer_class(self):
        if settings.DEBUG or (
            self.request.user.is_authenticated
            and getattr(self.request.user, "role", None) == "admin"
        ):
            return RestaurantSerializer
        return RestaurantPublicSerializer

    @action(detail=True, methods=["post"], permission_classes=[permissions.IsAuthenticated])
    def toggle_orders(self, request, slug=None):
        """Toggle whether the restaurant is accepting orders."""
        restaurant = self.get_object()
        restaurant.is_accepting_orders = not restaurant.is_accepting_orders
        restaurant.save(update_fields=["is_accepting_orders"])
        return Response({"is_accepting_orders": restaurant.is_accepting_orders})

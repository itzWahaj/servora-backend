from rest_framework import viewsets, permissions, status, mixins
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.menu.models import MenuItem
from .models import Address, CustomerProfile, FavoriteItem
from .serializers import (
    AddressSerializer,
    CustomerProfileSerializer,
    FavoriteItemSerializer,
    FavoriteToggleSerializer,
)


class AddressViewSet(viewsets.ModelViewSet):
    """CRUD for user delivery addresses."""

    serializer_class = AddressSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Address.objects.filter(user=self.request.user)

    @action(detail=True, methods=["post"])
    def set_default(self, request, pk=None):
        """Set an address as the default delivery address."""
        address = self.get_object()
        address.is_default = True
        address.save()
        return Response(AddressSerializer(address).data)


class CustomerProfileViewSet(viewsets.GenericViewSet):
    """View and update the current customer's profile."""

    serializer_class = CustomerProfileSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        profile, _ = CustomerProfile.objects.get_or_create(
            user=self.request.user,
            defaults={"full_name": self.request.user.email.split("@")[0]},
        )
        return profile

    @action(detail=False, methods=["get", "patch"])
    def me(self, request):
        profile = self.get_object()
        if request.method == "PATCH":
            serializer = self.get_serializer(profile, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)
        return Response(self.get_serializer(profile).data)

    @action(detail=False, methods=["get"])
    def loyalty(self, request):
        """Loyalty summary for the signed-in customer."""
        profile = self.get_object()
        data = self.get_serializer(profile).data
        return Response(
            {
                "loyalty_points": data["loyalty_points"],
                "loyalty_tier": data["loyalty_tier"],
                "orders_count": data["orders_count"],
                "lifetime_spend": data["lifetime_spend"],
                "favorites_count": data["favorites_count"],
                "points_per_rupees": 100,
            }
        )

    @action(detail=False, methods=["get"])
    def directory(self, request):
        """Restaurant ops — customer directory for the active restaurant only."""
        from collections import Counter

        from django.db.models import Sum, Count, Max

        from rest_framework.exceptions import APIException

        from apps.accounts.models import RestaurantMembership
        from apps.accounts.tenancy import OPS_ROLES, resolve_restaurant
        from apps.orders.models import Order

        try:
            restaurant, _ = resolve_restaurant(request, required_roles=OPS_ROLES)
        except APIException as exc:
            return Response(
                {"detail": exc.detail},
                status=exc.status_code,
            )

        member_ids = RestaurantMembership.objects.filter(
            restaurant=restaurant,
            role=RestaurantMembership.Role.CUSTOMER,
            is_active=True,
        ).values_list("user_id", flat=True)

        profiles = (
            CustomerProfile.objects.filter(user_id__in=member_ids)
            .select_related("user")
            .prefetch_related("user__favorites__menu_item", "user__addresses")
        )

        rows = []
        for profile in profiles:
            user = profile.user
            delivered = Order.objects.filter(
                customer=user,
                restaurant=restaurant,
                status=Order.Status.DELIVERED,
            )
            agg = delivered.aggregate(
                spend=Sum("total"),
                count=Count("id"),
                last=Max("placed_at"),
            )
            item_names = []
            for order in Order.objects.filter(
                customer=user, restaurant=restaurant
            ).prefetch_related("items"):
                for item in order.items.all():
                    item_names.extend([item.item_name] * item.quantity)
            favorite_item = (
                Counter(item_names).most_common(1)[0][0] if item_names else "—"
            )
            default_addr = (
                user.addresses.filter(is_default=True).first() or user.addresses.first()
            )
            address = ""
            if default_addr:
                address = f"{default_addr.address_line_1}, {default_addr.city}"

            rows.append(
                {
                    "id": user.id,
                    "name": profile.full_name or user.email,
                    "email": user.email,
                    "phone": user.phone or "",
                    "orders_count": agg["count"] or 0,
                    "lifetime_spend": float(agg["spend"] or 0),
                    "loyalty_points": profile.loyalty_points,
                    "tier": profile.loyalty_tier_for(restaurant.id),
                    "favorites_count": user.favorites.filter(
                        menu_item__category__restaurant=restaurant
                    ).count(),
                    "favorite_item": favorite_item,
                    "last_order": agg["last"].isoformat() if agg["last"] else "",
                    "address": address,
                    "restaurant_id": restaurant.id,
                }
            )

        rows.sort(key=lambda r: r["lifetime_spend"], reverse=True)
        return Response(rows)


class FavoriteViewSet(
    mixins.ListModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Customer favourites — list + delete by favorite row id."""

    serializer_class = FavoriteItemSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return FavoriteItem.objects.filter(user=self.request.user).select_related(
            "menu_item"
        )

    @action(detail=False, methods=["post"])
    def toggle(self, request):
        """Add or remove a favourite by menu_item_id."""
        ser = FavoriteToggleSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        menu_item_id = ser.validated_data["menu_item_id"]

        try:
            menu_item = MenuItem.objects.get(pk=menu_item_id)
        except MenuItem.DoesNotExist:
            return Response(
                {"detail": "Menu item not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        fav, created = FavoriteItem.objects.get_or_create(
            user=request.user, menu_item=menu_item
        )
        if not created:
            fav.delete()
            return Response(
                {"favorited": False, "menu_item_id": menu_item_id},
                status=status.HTTP_200_OK,
            )
        return Response(
            {
                "favorited": True,
                "menu_item_id": menu_item_id,
                "favorite": FavoriteItemSerializer(fav).data,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["get"])
    def ids(self, request):
        """Lightweight list of favourited menu item IDs."""
        ids = list(
            FavoriteItem.objects.filter(user=request.user).values_list(
                "menu_item_id", flat=True
            )
        )
        return Response({"ids": ids})

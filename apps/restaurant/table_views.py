"""Owner/admin table CRUD + waiter-readable active tables."""

from __future__ import annotations

from rest_framework import status, viewsets
from rest_framework.response import Response

from apps.accounts.permissions import IsRestaurantStaff, attach_restaurant_context
from apps.accounts.tenancy import OPS_ROLES, STAFF_ROLES

from .models import RestaurantTable
from .table_serializers import RestaurantTableSerializer, RestaurantTableWriteSerializer


class RestaurantTableViewSet(viewsets.ViewSet):
    """
    GET/POST /api/restaurant/tables/
    PATCH/DELETE /api/restaurant/tables/{id}/
    """

    permission_classes = [IsRestaurantStaff]

    def list(self, request):
        restaurant, membership = attach_restaurant_context(
            request, required_roles=STAFF_ROLES
        )
        qs = RestaurantTable.objects.filter(restaurant=restaurant).order_by(
            "sort_order", "label"
        )
        # Waiter/kitchen: active tables only
        if membership.role not in OPS_ROLES:
            qs = qs.filter(is_active=True)
        return Response(RestaurantTableSerializer(qs, many=True).data)

    def create(self, request):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        ser = RestaurantTableWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        label = data.get("label")
        if not label:
            return Response(
                {"label": ["This field is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if RestaurantTable.objects.filter(
            restaurant=restaurant, label__iexact=label
        ).exists():
            return Response(
                {"detail": "A table with this label already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        table = RestaurantTable.objects.create(
            restaurant=restaurant,
            label=label,
            is_active=data.get("is_active", True),
            sort_order=data.get("sort_order", 0),
        )
        return Response(
            RestaurantTableSerializer(table).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request, pk=None):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        table = RestaurantTable.objects.filter(pk=pk, restaurant=restaurant).first()
        if table is None:
            return Response(status=status.HTTP_404_NOT_FOUND)

        ser = RestaurantTableWriteSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        if "label" in data:
            label = data["label"]
            if (
                RestaurantTable.objects.filter(
                    restaurant=restaurant, label__iexact=label
                )
                .exclude(pk=table.pk)
                .exists()
            ):
                return Response(
                    {"detail": "A table with this label already exists."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            table.label = label
        if "is_active" in data:
            table.is_active = data["is_active"]
        if "sort_order" in data:
            table.sort_order = data["sort_order"]
        table.save()
        return Response(RestaurantTableSerializer(table).data)

    def destroy(self, request, pk=None):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        table = RestaurantTable.objects.filter(pk=pk, restaurant=restaurant).first()
        if table is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        # Soft-disable so historical orders keep FK
        table.is_active = False
        table.save(update_fields=["is_active", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)

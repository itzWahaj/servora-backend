"""
Restaurant owner/admin CRUD for vouchers.

Each voucher belongs to exactly one restaurant (tenant). Codes are unique
per restaurant — Restaurant A and B may both use WELCOME10 independently.
Customers can only redeem a code against the restaurant they are ordering from.
"""

from __future__ import annotations

from rest_framework import status, viewsets
from rest_framework.response import Response

from apps.accounts.permissions import IsRestaurantOps, attach_restaurant_context
from apps.accounts.tenancy import OPS_ROLES

from .models import Voucher
from .voucher_serializers import VoucherSerializer, VoucherWriteSerializer


class RestaurantVoucherViewSet(viewsets.ViewSet):
    """
    GET/POST   /api/restaurant/vouchers/
    GET/PATCH/DELETE /api/restaurant/vouchers/{id}/

    Scoped to the active restaurant from X-Restaurant-Id / membership.
    """

    permission_classes = [IsRestaurantOps]

    def list(self, request):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        qs = Voucher.objects.filter(restaurant=restaurant).order_by("-created_at")
        return Response(VoucherSerializer(qs, many=True).data)

    def retrieve(self, request, pk=None):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        voucher = Voucher.objects.filter(pk=pk, restaurant=restaurant).first()
        if voucher is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(VoucherSerializer(voucher).data)

    def create(self, request):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        ser = VoucherWriteSerializer(
            data=request.data, context={"creating": True}
        )
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        if Voucher.objects.filter(
            restaurant=restaurant, code__iexact=data["code"]
        ).exists():
            return Response(
                {"code": ["A voucher with this code already exists for your restaurant."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        voucher = Voucher.objects.create(
            restaurant=restaurant,
            code=data["code"],
            description=data.get("description", ""),
            discount_type=data["discount_type"],
            discount_value=data["discount_value"],
            max_discount=data.get("max_discount"),
            min_subtotal=data.get("min_subtotal", 0),
            max_uses=data.get("max_uses"),
            is_active=data.get("is_active", True),
            allow_guests=data.get("allow_guests", True),
            allow_customers=data.get("allow_customers", True),
            valid_from=data.get("valid_from"),
            valid_until=data.get("valid_until"),
        )
        return Response(
            VoucherSerializer(voucher).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request, pk=None):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        voucher = Voucher.objects.filter(pk=pk, restaurant=restaurant).first()
        if voucher is None:
            return Response(status=status.HTTP_404_NOT_FOUND)

        ser = VoucherWriteSerializer(
            data=request.data,
            partial=True,
            instance=voucher,
            context={"creating": False},
        )
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        if "code" in data:
            if (
                Voucher.objects.filter(restaurant=restaurant, code__iexact=data["code"])
                .exclude(pk=voucher.pk)
                .exists()
            ):
                return Response(
                    {
                        "code": [
                            "A voucher with this code already exists for your restaurant."
                        ]
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            voucher.code = data["code"]

        for field in (
            "description",
            "discount_type",
            "discount_value",
            "max_discount",
            "min_subtotal",
            "max_uses",
            "is_active",
            "allow_guests",
            "allow_customers",
            "valid_from",
            "valid_until",
        ):
            if field in data:
                setattr(voucher, field, data[field])

        voucher.save()
        return Response(VoucherSerializer(voucher).data)

    def destroy(self, request, pk=None):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        voucher = Voucher.objects.filter(pk=pk, restaurant=restaurant).first()
        if voucher is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        # Soft-disable so historical order.voucher_code snapshots stay meaningful
        voucher.is_active = False
        voucher.save(update_fields=["is_active", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)

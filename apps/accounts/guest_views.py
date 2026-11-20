"""Guest checkout — place delivery orders without a prior account."""

from __future__ import annotations

import re
import secrets

from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.restaurant.models import Restaurant

from .models import Address, CustomerProfile
from .serializers import AddressSerializer
from .tenancy import ensure_customer_membership, membership_payload

User = get_user_model()


def _normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) >= 12 and digits.startswith("92"):
        digits = "0" + digits[2:]
    if len(digits) == 10 and digits.startswith("3"):
        digits = "0" + digits
    return digits[:11]


def _is_valid_pk_mobile(phone: str) -> bool:
    """Pakistani mobile: 03 followed by 9 digits."""
    return bool(re.fullmatch(r"03\d{9}", phone or ""))


class GuestCheckoutView(APIView):
    """
    Create or reuse a lightweight customer from name + phone + address,
    attach customer membership for the given restaurant, return JWT.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes: list = []

    @transaction.atomic
    def post(self, request):
        full_name = (request.data.get("full_name") or "").strip()
        phone_raw = (request.data.get("phone") or "").strip()
        address_line_1 = (request.data.get("address_line_1") or "").strip()
        address_line_2 = (request.data.get("address_line_2") or "").strip()
        city = (request.data.get("city") or "").strip() or "City"
        label = (request.data.get("label") or "other").strip().lower()
        if label not in ("home", "work", "other"):
            label = "other"

        restaurant_id = request.data.get("restaurant_id")
        try:
            restaurant = Restaurant.objects.get(pk=int(restaurant_id), is_active=True)
        except (TypeError, ValueError, Restaurant.DoesNotExist):
            return Response(
                {"detail": "restaurant_id is required and must be a valid restaurant."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        phone = _normalize_phone(phone_raw)
        if len(full_name) < 2:
            return Response(
                {"detail": "Enter your name."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not _is_valid_pk_mobile(phone):
            return Response(
                {
                    "detail": "Phone must be 11 digits starting with 03 (e.g. 03xxxxxxxxx)."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(address_line_1) < 5:
            return Response(
                {"detail": "Enter a delivery street address."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        lat = request.data.get("latitude")
        lng = request.data.get("longitude")
        try:
            latitude = round(float(lat), 6) if lat not in (None, "") else None
        except (TypeError, ValueError):
            latitude = None
        try:
            longitude = round(float(lng), 6) if lng not in (None, "") else None
        except (TypeError, ValueError):
            longitude = None

        email = f"guest_{phone}@guest.local"
        user = User.objects.filter(phone=phone).first()
        if user is None:
            user = User.objects.filter(email__iexact=email).first()
        # Legacy guest emails from single-tenant era
        if user is None:
            legacy = f"guest_{phone}@guest.foodieslounge.local"
            user = User.objects.filter(email__iexact=legacy).first()

        created = False
        if user is None:
            user = User.objects.create_user(
                email=email,
                password=secrets.token_urlsafe(24),
                phone=phone,
                role=User.Role.CUSTOMER,
            )
            created = True
        else:
            if user.role == User.Role.PLATFORM_ADMIN:
                return Response(
                    {"detail": "Invalid account for guest checkout."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not user.phone:
                user.phone = phone
                user.save(update_fields=["phone"])

        profile, _ = CustomerProfile.objects.get_or_create(
            user=user,
            defaults={"full_name": full_name},
        )
        if profile.full_name != full_name:
            profile.full_name = full_name
            profile.save(update_fields=["full_name"])

        membership = ensure_customer_membership(user, restaurant)

        Address.objects.filter(user=user, is_default=True).update(is_default=False)
        address = Address.objects.create(
            user=user,
            label=label,
            address_line_1=address_line_1,
            address_line_2=address_line_2,
            city=city,
            latitude=latitude,
            longitude=longitude,
            is_default=True,
        )

        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "created": created,
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "phone": user.phone or phone,
                    "full_name": profile.full_name,
                },
                "address": AddressSerializer(address).data,
                "restaurant": {
                    "id": restaurant.id,
                    "slug": restaurant.slug,
                    "name": restaurant.name,
                },
                "membership": membership_payload(membership),
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

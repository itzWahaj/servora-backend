"""Platform super-admin APIs — provision restaurants and owners."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import RestaurantMembership, StaffProfile
from apps.accounts.permissions import IsPlatformAdmin
from apps.restaurant.models import Restaurant
from apps.restaurant.serializers import RestaurantSerializer

User = get_user_model()


class PlatformProvisionSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    slug = serializers.SlugField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True, default="")
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    address = serializers.CharField(required=False, allow_blank=True, default="")
    description = serializers.CharField(required=False, allow_blank=True, default="")
    owner_email = serializers.EmailField()
    owner_password = serializers.CharField(min_length=8, write_only=True)
    owner_full_name = serializers.CharField(max_length=150, required=False, default="")


class PlatformOwnerSerializer(serializers.Serializer):
    owner_email = serializers.EmailField()
    owner_password = serializers.CharField(
        min_length=8, write_only=True, required=False, allow_blank=True
    )
    owner_full_name = serializers.CharField(max_length=150, required=False, default="")
    replace_existing = serializers.BooleanField(default=False)


class PlatformRestaurantViewSet(viewsets.ViewSet):
    """GET/POST /api/platform/restaurants/"""

    permission_classes = [IsPlatformAdmin]

    def list(self, request):
        qs = Restaurant.objects.all().order_by("name")
        data = []
        for r in qs:
            owners = RestaurantMembership.objects.filter(
                restaurant=r,
                role=RestaurantMembership.Role.OWNER,
                is_active=True,
            ).select_related("user")
            payload = RestaurantSerializer(r).data
            payload["owners"] = [
                {"id": m.user_id, "email": m.user.email, "role": m.role}
                for m in owners
            ]
            data.append(payload)
        return Response(data)

    def retrieve(self, request, pk=None):
        restaurant = get_object_or_404(Restaurant, pk=pk)
        payload = RestaurantSerializer(restaurant).data
        owners = RestaurantMembership.objects.filter(
            restaurant=restaurant,
            role=RestaurantMembership.Role.OWNER,
            is_active=True,
        ).select_related("user")
        payload["owners"] = [
            {"id": m.user_id, "email": m.user.email, "role": m.role} for m in owners
        ]
        return Response(payload)

    @transaction.atomic
    def create(self, request):
        ser = PlatformProvisionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        slug = (data.get("slug") or slugify(data["name"]) or "restaurant").strip()
        if Restaurant.objects.filter(slug=slug).exists():
            return Response(
                {"detail": f"Slug '{slug}' already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        owner_email = data["owner_email"].lower().strip()
        if User.objects.filter(email__iexact=owner_email).exists():
            return Response(
                {"detail": "Owner email already registered."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        restaurant = Restaurant.objects.create(
            name=data["name"].strip(),
            slug=slug,
            phone=data.get("phone") or "",
            email=data.get("email") or "",
            address=data.get("address") or "",
            description=data.get("description") or "",
        )

        owner = User.objects.create_user(
            email=owner_email,
            password=data["owner_password"],
            role=User.Role.ADMIN,
            is_staff=False,
            is_superuser=False,
        )
        full_name = (data.get("owner_full_name") or owner_email.split("@")[0]).strip()
        StaffProfile.objects.create(
            user=owner,
            full_name=full_name,
            staff_role=StaffProfile.StaffRole.ADMIN,
        )
        RestaurantMembership.objects.create(
            user=owner,
            restaurant=restaurant,
            role=RestaurantMembership.Role.OWNER,
            is_active=True,
        )

        payload = RestaurantSerializer(restaurant).data
        payload["owner"] = {"id": owner.id, "email": owner.email}
        return Response(payload, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="owners")
    @transaction.atomic
    def owners(self, request, pk=None):
        """Attach or replace the owner for a restaurant."""
        restaurant = get_object_or_404(Restaurant, pk=pk)
        ser = PlatformOwnerSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        owner_email = data["owner_email"].lower().strip()

        user = User.objects.filter(email__iexact=owner_email).first()
        if user is None:
            password = data.get("owner_password")
            if not password:
                return Response(
                    {"detail": "owner_password required when creating a new user."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user = User.objects.create_user(
                email=owner_email,
                password=password,
                role=User.Role.ADMIN,
                is_staff=False,
                is_superuser=False,
            )
            StaffProfile.objects.create(
                user=user,
                full_name=(data.get("owner_full_name") or owner_email.split("@")[0]),
                staff_role=StaffProfile.StaffRole.ADMIN,
            )
        else:
            if user.role == User.Role.PLATFORM_ADMIN:
                return Response(
                    {"detail": "Cannot assign platform admin as restaurant owner."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if data.get("owner_password"):
                user.set_password(data["owner_password"])
            user.role = User.Role.ADMIN
            user.is_superuser = False
            user.save()

        if data.get("replace_existing"):
            RestaurantMembership.objects.filter(
                restaurant=restaurant,
                role=RestaurantMembership.Role.OWNER,
            ).exclude(user=user).update(role=RestaurantMembership.Role.ADMIN)

        membership, _ = RestaurantMembership.objects.update_or_create(
            user=user,
            restaurant=restaurant,
            defaults={
                "role": RestaurantMembership.Role.OWNER,
                "is_active": True,
            },
        )
        return Response(
            {
                "restaurant_id": restaurant.id,
                "owner": {"id": user.id, "email": user.email},
                "membership_role": membership.role,
            }
        )


class PlatformHealthView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        return Response(
            {
                "role": "platform_admin",
                "restaurants": Restaurant.objects.count(),
            }
        )

"""Restaurant-scoped staff membership management (owner/admin)."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import serializers, status, viewsets
from rest_framework.response import Response

from apps.accounts.models import RestaurantMembership, StaffProfile
from apps.accounts.permissions import IsRestaurantOps, attach_restaurant_context
from apps.accounts.tenancy import OPS_ROLES

User = get_user_model()


def _staff_role_for_membership(role: str) -> str:
    if role == RestaurantMembership.Role.KITCHEN:
        return StaffProfile.StaffRole.KITCHEN
    if role == RestaurantMembership.Role.WAITER:
        return StaffProfile.StaffRole.WAITER
    if role == RestaurantMembership.Role.DELIVERY:
        return StaffProfile.StaffRole.DELIVERY
    return StaffProfile.StaffRole.ADMIN


class MembershipSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = RestaurantMembership
        fields = (
            "id",
            "user_id",
            "email",
            "full_name",
            "role",
            "is_active",
            "created_at",
        )
        read_only_fields = ("id", "created_at")

    def get_full_name(self, obj):
        staff = getattr(obj.user, "staff_profile", None)
        if staff and staff.full_name:
            return staff.full_name
        customer = getattr(obj.user, "customer_profile", None)
        if customer and customer.full_name:
            return customer.full_name
        return obj.user.email


class StaffInviteSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(min_length=8, write_only=True, required=False)
    full_name = serializers.CharField(max_length=150, required=False, default="")
    role = serializers.ChoiceField(
        choices=[
            RestaurantMembership.Role.ADMIN,
            RestaurantMembership.Role.KITCHEN,
            RestaurantMembership.Role.WAITER,
            RestaurantMembership.Role.DELIVERY,
            RestaurantMembership.Role.OWNER,
        ]
    )


class MembershipViewSet(viewsets.ViewSet):
    """GET/POST /api/restaurant/memberships/"""

    permission_classes = [IsRestaurantOps]

    def list(self, request):
        restaurant, _ = attach_restaurant_context(request, required_roles=OPS_ROLES)
        qs = (
            RestaurantMembership.objects.filter(restaurant=restaurant)
            .exclude(role=RestaurantMembership.Role.CUSTOMER)
            .select_related("user", "user__staff_profile", "user__customer_profile")
            .order_by("role", "user__email")
        )
        return Response(MembershipSerializer(qs, many=True).data)

    @transaction.atomic
    def create(self, request):
        restaurant, actor = attach_restaurant_context(
            request, required_roles=OPS_ROLES
        )
        ser = StaffInviteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        role = data["role"]

        if role == RestaurantMembership.Role.OWNER and actor.role != (
            RestaurantMembership.Role.OWNER
        ):
            return Response(
                {"detail": "Only an owner can assign the owner role."},
                status=status.HTTP_403_FORBIDDEN,
            )

        email = data["email"].lower().strip()
        if User.objects.filter(
            email__iexact=email, role=User.Role.PLATFORM_ADMIN
        ).exists():
            return Response(
                {"detail": "Cannot invite platform admin as restaurant staff."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            password = data.get("password")
            if not password:
                return Response(
                    {"detail": "password is required for new users."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user = User.objects.create_user(
                email=email,
                password=password,
                role=User.Role.STAFF
                if role
                in (
                    RestaurantMembership.Role.KITCHEN,
                    RestaurantMembership.Role.WAITER,
                    RestaurantMembership.Role.DELIVERY,
                )
                else User.Role.ADMIN,
                is_staff=False,
                is_superuser=False,
            )
            StaffProfile.objects.create(
                user=user,
                full_name=(data.get("full_name") or email.split("@")[0]),
                staff_role=_staff_role_for_membership(role),
            )
        else:
            if data.get("full_name") or role:
                StaffProfile.objects.update_or_create(
                    user=user,
                    defaults={
                        "full_name": data.get("full_name")
                        or getattr(
                            getattr(user, "staff_profile", None),
                            "full_name",
                            email.split("@")[0],
                        ),
                        "staff_role": _staff_role_for_membership(role),
                    },
                )
            if data.get("password"):
                user.set_password(data["password"])
                user.save(update_fields=["password"])

        membership, created = RestaurantMembership.objects.update_or_create(
            user=user,
            restaurant=restaurant,
            defaults={"role": role, "is_active": True},
        )
        return Response(
            MembershipSerializer(membership).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    def partial_update(self, request, pk=None):
        restaurant, actor = attach_restaurant_context(
            request, required_roles=OPS_ROLES
        )
        membership = (
            RestaurantMembership.objects.filter(pk=pk, restaurant=restaurant)
            .select_related("user")
            .first()
        )
        if membership is None:
            return Response(status=status.HTTP_404_NOT_FOUND)

        role = request.data.get("role")
        is_active = request.data.get("is_active")
        if role is not None:
            if role == RestaurantMembership.Role.OWNER and actor.role != (
                RestaurantMembership.Role.OWNER
            ):
                return Response(
                    {"detail": "Only an owner can assign the owner role."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if role == RestaurantMembership.Role.CUSTOMER:
                return Response(
                    {"detail": "Use customer flows for customer memberships."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            membership.role = role
            StaffProfile.objects.update_or_create(
                user=membership.user,
                defaults={
                    "full_name": getattr(
                        getattr(membership.user, "staff_profile", None),
                        "full_name",
                        membership.user.email.split("@")[0],
                    ),
                    "staff_role": _staff_role_for_membership(role),
                },
            )
        if is_active is not None:
            membership.is_active = bool(is_active)
        membership.save()
        return Response(MembershipSerializer(membership).data)

    def destroy(self, request, pk=None):
        restaurant, actor = attach_restaurant_context(
            request, required_roles=OPS_ROLES
        )
        membership = RestaurantMembership.objects.filter(
            pk=pk, restaurant=restaurant
        ).first()
        if membership is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if membership.role == RestaurantMembership.Role.OWNER and actor.role != (
            RestaurantMembership.Role.OWNER
        ):
            return Response(
                {"detail": "Only an owner can remove an owner."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if membership.user_id == request.user.id:
            return Response(
                {"detail": "Cannot remove your own membership."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        membership.is_active = False
        membership.save(update_fields=["is_active", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)

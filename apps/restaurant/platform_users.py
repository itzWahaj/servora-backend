"""Platform-wide user directory and membership management."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import RestaurantMembership, StaffProfile
from apps.accounts.permissions import IsPlatformAdmin
from apps.restaurant.models import PlatformAuditLog, Restaurant
from apps.restaurant.platform_audit import log_platform_action

User = get_user_model()

STAFF_INVITE_ROLES = (
    RestaurantMembership.Role.OWNER,
    RestaurantMembership.Role.ADMIN,
    RestaurantMembership.Role.KITCHEN,
    RestaurantMembership.Role.WAITER,
    RestaurantMembership.Role.DELIVERY,
)


def _staff_role_for(role: str) -> str:
    if role == RestaurantMembership.Role.KITCHEN:
        return StaffProfile.StaffRole.KITCHEN
    if role == RestaurantMembership.Role.WAITER:
        return StaffProfile.StaffRole.WAITER
    if role == RestaurantMembership.Role.DELIVERY:
        return StaffProfile.StaffRole.DELIVERY
    return StaffProfile.StaffRole.ADMIN


def _safe_staff_profile(user):
    try:
        return user.staff_profile
    except StaffProfile.DoesNotExist:
        return None


def _safe_customer_profile(user):
    try:
        return user.customer_profile
    except Exception:
        return None


def _user_payload(user) -> dict:
    memberships = [
        {
            "id": m.id,
            "restaurant_id": m.restaurant_id,
            "restaurant_name": m.restaurant.name,
            "restaurant_slug": m.restaurant.slug,
            "role": m.role,
            "is_active": m.is_active,
        }
        for m in user.memberships.all()
    ]
    staff = _safe_staff_profile(user)
    customer = _safe_customer_profile(user)
    stored_name = (
        ((staff.full_name if staff else "") or "").strip()
        or ((customer.full_name if customer else "") or "").strip()
    )
    return {
        "id": user.id,
        "email": user.email,
        "phone": user.phone or "",
        "role": user.role,
        "is_active": user.is_active,
        "is_platform_admin": user.role == User.Role.PLATFORM_ADMIN,
        "full_name": stored_name or user.email.split("@")[0],
        "staff_role": staff.staff_role if staff else None,
        "memberships": memberships,
        "created_at": user.created_at.isoformat()
        if getattr(user, "created_at", None)
        else None,
    }


class PlatformUserInviteSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(min_length=8, write_only=True, required=False)
    full_name = serializers.CharField(max_length=150, required=False, default="")
    restaurant_id = serializers.IntegerField()
    membership_role = serializers.ChoiceField(choices=STAFF_INVITE_ROLES)


class PlatformUserPatchSerializer(serializers.Serializer):
    is_active = serializers.BooleanField(required=False)
    password = serializers.CharField(min_length=8, write_only=True, required=False)
    full_name = serializers.CharField(max_length=150, required=False, allow_blank=True)


class PlatformMembershipPatchSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=STAFF_INVITE_ROLES, required=False)
    is_active = serializers.BooleanField(required=False)


class PlatformUserListView(APIView):
    """GET /api/platform/users/ — directory across tenants."""

    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        q = (request.query_params.get("q") or "").strip()
        role = (request.query_params.get("role") or "").strip().lower()
        restaurant_id = request.query_params.get("restaurant")
        scope = (request.query_params.get("scope") or "staff").strip().lower()

        qs = User.objects.all().order_by("-id")
        qs = qs.prefetch_related(
            Prefetch(
                "memberships",
                queryset=RestaurantMembership.objects.select_related("restaurant").order_by(
                    "restaurant__name"
                ),
            ),
            "staff_profile",
            "customer_profile",
        )

        if scope == "staff":
            qs = qs.filter(
                Q(role=User.Role.PLATFORM_ADMIN)
                | Q(role__in=[User.Role.ADMIN, User.Role.STAFF])
                | Q(
                    memberships__role__in=STAFF_INVITE_ROLES,
                    memberships__is_active=True,
                )
            ).distinct()
        elif scope == "customers":
            qs = qs.filter(role=User.Role.CUSTOMER).distinct()
        elif scope == "platform":
            qs = qs.filter(role=User.Role.PLATFORM_ADMIN)
        # scope == "all" → no extra filter


        if q:
            qs = qs.filter(
                Q(email__icontains=q)
                | Q(staff_profile__full_name__icontains=q)
                | Q(customer_profile__full_name__icontains=q)
                | Q(phone__icontains=q)
            )
        if role == "platform_admin":
            qs = qs.filter(role=User.Role.PLATFORM_ADMIN)
        elif role in STAFF_INVITE_ROLES:
            qs = qs.filter(memberships__role=role).distinct()
        if restaurant_id not in (None, ""):
            try:
                rid = int(restaurant_id)
            except (TypeError, ValueError):
                return Response(
                    {"detail": "restaurant must be an integer id."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            qs = qs.filter(memberships__restaurant_id=rid).distinct()

        limit = min(int(request.query_params.get("limit") or 100), 300)
        users = list(qs[:limit])
        return Response(
            {
                "count": len(users),
                "results": [_user_payload(u) for u in users],
            }
        )

    @transaction.atomic
    def post(self, request):
        """Invite / attach staff to a restaurant."""
        ser = PlatformUserInviteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        restaurant = get_object_or_404(Restaurant, pk=data["restaurant_id"])
        email = data["email"].lower().strip()
        role = data["membership_role"]

        if User.objects.filter(
            email__iexact=email, role=User.Role.PLATFORM_ADMIN
        ).exists():
            return Response(
                {"detail": "Cannot attach platform admin as restaurant staff."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(email__iexact=email).first()
        created = False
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
                staff_role=_staff_role_for(role),
            )
            created = True
        else:
            if data.get("password"):
                user.set_password(data["password"])
                user.save(update_fields=["password"])
            if data.get("full_name") or role:
                existing_staff = _safe_staff_profile(user)
                StaffProfile.objects.update_or_create(
                    user=user,
                    defaults={
                        "full_name": (data.get("full_name") or "").strip()
                        or (
                            (existing_staff.full_name if existing_staff else "")
                            or email.split("@")[0]
                        ),
                        "staff_role": _staff_role_for(role),
                    },
                )

        membership, _ = RestaurantMembership.objects.update_or_create(
            user=user,
            restaurant=restaurant,
            defaults={"role": role, "is_active": True},
        )
        log_platform_action(
            request=request,
            action=PlatformAuditLog.Action.OWNER_ASSIGNED
            if role == RestaurantMembership.Role.OWNER
            else PlatformAuditLog.Action.RESTAURANT_UPDATED,
            summary=f"{'Created' if created else 'Attached'} {user.email} as {role} on '{restaurant.name}'",
            restaurant=restaurant,
            metadata={
                "user_email": user.email,
                "membership_role": role,
                "membership_id": membership.id,
                "created": created,
            },
        )
        user = (
            User.objects.prefetch_related(
                Prefetch(
                    "memberships",
                    queryset=RestaurantMembership.objects.select_related("restaurant"),
                ),
                "staff_profile",
                "customer_profile",
            ).get(pk=user.pk)
        )
        return Response(
            _user_payload(user),
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class PlatformUserDetailView(APIView):
    """PATCH /api/platform/users/{id}/ — activate / password / name."""

    permission_classes = [IsPlatformAdmin]

    @transaction.atomic
    def patch(self, request, pk):
        user = get_object_or_404(
            User.objects.prefetch_related(
                Prefetch(
                    "memberships",
                    queryset=RestaurantMembership.objects.select_related("restaurant"),
                ),
                "staff_profile",
                "customer_profile",
            ),
            pk=pk,
        )
        if user.id == request.user.id and request.data.get("is_active") is False:
            return Response(
                {"detail": "Cannot deactivate your own platform account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ser = PlatformUserPatchSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        if "is_active" in data:
            user.is_active = bool(data["is_active"])
            user.save(update_fields=["is_active"])
        if data.get("password"):
            user.set_password(data["password"])
            user.save(update_fields=["password"])
            log_platform_action(
                request=request,
                action=PlatformAuditLog.Action.OWNER_PASSWORD_RESET,
                summary=f"Reset password for {user.email}",
                restaurant=None,
                metadata={"user_email": user.email},
            )
        if "full_name" in data and data["full_name"] is not None:
            existing_staff = _safe_staff_profile(user)
            StaffProfile.objects.update_or_create(
                user=user,
                defaults={
                    "full_name": (data["full_name"] or "").strip()
                    or user.email.split("@")[0],
                    "staff_role": (
                        existing_staff.staff_role
                        if existing_staff
                        else StaffProfile.StaffRole.ADMIN
                    ),
                },
            )
            user.__dict__.pop("staff_profile", None)
        user.refresh_from_db()
        return Response(_user_payload(user))


class PlatformMembershipDetailView(APIView):
    """PATCH /api/platform/memberships/{id}/ — change role / deactivate."""

    permission_classes = [IsPlatformAdmin]

    def patch(self, request, pk):
        membership = get_object_or_404(
            RestaurantMembership.objects.select_related("user", "restaurant"),
            pk=pk,
        )
        ser = PlatformMembershipPatchSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        if "role" in data:
            membership.role = data["role"]
            existing_staff = _safe_staff_profile(membership.user)
            StaffProfile.objects.update_or_create(
                user=membership.user,
                defaults={
                    "full_name": (
                        (existing_staff.full_name if existing_staff else "")
                        or membership.user.email.split("@")[0]
                    ),
                    "staff_role": _staff_role_for(data["role"]),
                },
            )
        if "is_active" in data:
            membership.is_active = bool(data["is_active"])
        membership.save()
        return Response(
            {
                "id": membership.id,
                "user_id": membership.user_id,
                "restaurant_id": membership.restaurant_id,
                "role": membership.role,
                "is_active": membership.is_active,
            }
        )

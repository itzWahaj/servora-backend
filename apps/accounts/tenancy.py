"""Restaurant tenant resolution helpers."""

from __future__ import annotations

from django.http import HttpRequest
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.restaurant.models import Restaurant

from .models import RestaurantMembership, User

STAFF_ROLES = frozenset(
    {
        RestaurantMembership.Role.OWNER,
        RestaurantMembership.Role.ADMIN,
        RestaurantMembership.Role.KITCHEN,
        RestaurantMembership.Role.WAITER,
        RestaurantMembership.Role.DELIVERY,
    }
)
OPS_ROLES = frozenset(
    {
        RestaurantMembership.Role.OWNER,
        RestaurantMembership.Role.ADMIN,
    }
)
# Waiters may place dine-in orders and advance kanban; kitchen runs the board.
WAITER_ROLES = frozenset(
    {
        RestaurantMembership.Role.OWNER,
        RestaurantMembership.Role.ADMIN,
        RestaurantMembership.Role.WAITER,
    }
)
KANBAN_ROLES = frozenset(STAFF_ROLES)
HEADER_RESTAURANT_ID = "HTTP_X_RESTAURANT_ID"


def is_platform_admin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and getattr(user, "role", None) == User.Role.PLATFORM_ADMIN
    )


def active_memberships(user):
    if not user or not user.is_authenticated:
        return RestaurantMembership.objects.none()
    return (
        RestaurantMembership.objects.filter(user=user, is_active=True)
        .select_related("restaurant")
        .order_by("restaurant__name")
    )


def get_membership(user, restaurant_id: int | str | None):
    if restaurant_id is None or not user or not user.is_authenticated:
        return None
    try:
        rid = int(restaurant_id)
    except (TypeError, ValueError):
        return None
    return (
        RestaurantMembership.objects.filter(
            user=user, restaurant_id=rid, is_active=True
        )
        .select_related("restaurant")
        .first()
    )


def membership_payload(membership: RestaurantMembership) -> dict:
    r = membership.restaurant
    return {
        "restaurant_id": r.id,
        "slug": r.slug,
        "name": r.name,
        "role": membership.role,
        "logo_url": r.logo_url or "",
        "address": r.address or "",
        "is_accepting_orders": r.is_accepting_orders,
        "is_active": r.is_active,
    }


def _header_restaurant_id(request: HttpRequest):
    raw = request.META.get(HEADER_RESTAURANT_ID) or request.headers.get(
        "X-Restaurant-Id"
    )
    if raw in (None, ""):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise ValidationError({"detail": "X-Restaurant-Id must be an integer."})


def resolve_restaurant(
    request: HttpRequest,
    *,
    required_roles: frozenset[str] | set[str] | None = None,
    allow_query_param: bool = True,
) -> tuple[Restaurant, RestaurantMembership]:
    """
    Resolve the active restaurant for a tenant user.

    Uses X-Restaurant-Id when present; otherwise the sole staff membership
    (or sole membership matching required_roles).
    """
    user = request.user
    if is_platform_admin(user):
        raise PermissionDenied(
            "Platform admins cannot access restaurant ops endpoints."
        )

    memberships = active_memberships(user)
    if required_roles is not None:
        memberships = memberships.filter(role__in=required_roles)

    rid = _header_restaurant_id(request)
    if rid is None and allow_query_param:
        q = request.query_params.get("restaurant") or request.query_params.get(
            "restaurant_id"
        )
        if q not in (None, ""):
            try:
                rid = int(q)
            except (TypeError, ValueError):
                raise ValidationError(
                    {"detail": "restaurant must be an integer id."}
                )

    if rid is not None:
        membership = memberships.filter(restaurant_id=rid).first()
        if membership is None:
            raise PermissionDenied("No active membership for this restaurant.")
        return membership.restaurant, membership

    memberships = list(memberships)
    if len(memberships) == 1:
        m = memberships[0]
        return m.restaurant, m
    if not memberships:
        raise PermissionDenied("No restaurant membership found.")
    raise ValidationError(
        {
            "detail": "X-Restaurant-Id header is required when you belong to multiple restaurants.",
            "memberships": [membership_payload(m) for m in memberships],
        }
    )


def ensure_customer_membership(user, restaurant: Restaurant) -> RestaurantMembership:
    membership, created = RestaurantMembership.objects.get_or_create(
        user=user,
        restaurant=restaurant,
        defaults={
            "role": RestaurantMembership.Role.CUSTOMER,
            "is_active": True,
        },
    )
    if not created and not membership.is_active:
        membership.is_active = True
        membership.save(update_fields=["is_active", "updated_at"])
    return membership

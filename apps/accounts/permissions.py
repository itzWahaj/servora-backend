"""Membership-aware DRF permissions."""

from rest_framework import permissions

from .models import RestaurantMembership
from .tenancy import (
    KANBAN_ROLES,
    OPS_ROLES,
    STAFF_ROLES,
    active_memberships,
    get_membership,
    is_platform_admin,
    resolve_restaurant,
)


class IsPlatformAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return is_platform_admin(request.user)


class IsRestaurantStaff(permissions.BasePermission):
    """Any active staff membership (owner/admin/kitchen/delivery)."""

    required_roles = STAFF_ROLES

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if is_platform_admin(user):
            return False
        return active_memberships(user).filter(role__in=self.required_roles).exists()


class IsRestaurantOps(IsRestaurantStaff):
    """Owner or admin — settings, menu writes, staff invite."""

    required_roles = OPS_ROLES


class IsRestaurantKanban(IsRestaurantStaff):
    """Staff who may view/update orders for their restaurant."""

    required_roles = KANBAN_ROLES


class IsAdminOrReadOnly(permissions.BasePermission):
    """Public read; restaurant owner/admin write (not platform admin)."""

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if is_platform_admin(user):
            return False
        return active_memberships(user).filter(role__in=OPS_ROLES).exists()


class IsStaffOrAdmin(permissions.BasePermission):
    """Media upload for restaurant staff (ops + kitchen)."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if is_platform_admin(user):
            return False
        if getattr(user, "is_superuser", False):
            return True
        return active_memberships(user).filter(role__in=STAFF_ROLES).exists()


class IsOrderOwnerOrRestaurantStaff(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        user = request.user
        if obj.customer_id == user.id:
            return True
        membership = get_membership(user, obj.restaurant_id)
        return bool(
            membership and membership.role in KANBAN_ROLES and membership.is_active
        )


def attach_restaurant_context(request, *, required_roles=None):
    """Resolve and stash restaurant/membership on the request."""
    restaurant, membership = resolve_restaurant(
        request, required_roles=required_roles
    )
    request.restaurant = restaurant
    request.membership = membership
    return restaurant, membership

"""
Cutover: create platform super-admin, treat Foodie's Lounge as a tenant,
demote legacy global admins to restaurant owner/staff memberships.
"""

from __future__ import annotations

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import CustomerProfile, RestaurantMembership, StaffProfile
from apps.menu.catalog import DEFAULT_RESTAURANT, get_or_create_restaurant
from apps.orders.models import Order

User = get_user_model()


class Command(BaseCommand):
    help = (
        "Create platform_admin (separate from restaurants) and backfill "
        "Foodie's Lounge memberships for existing users."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--platform-email",
            default=os.environ.get(
                "PLATFORM_ADMIN_EMAIL", "platform@servora.com"
            ),
        )
        parser.add_argument(
            "--platform-password",
            default=os.environ.get("PLATFORM_ADMIN_PASSWORD", "PlatformAdmin123!"),
        )
        parser.add_argument(
            "--owner-email",
            default=os.environ.get("RESTAURANT_OWNER_EMAIL", "admin@foodieslounge.com"),
            help="Existing Foodie's Lounge ops admin to demote to owner.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        restaurant = get_or_create_restaurant()
        self.stdout.write(f"Tenant restaurant: {restaurant.name} (id={restaurant.id})")

        platform = self._ensure_platform_admin(
            options["platform_email"], options["platform_password"]
        )
        self.stdout.write(self.style.SUCCESS(f"Platform admin: {platform.email}"))

        owner = self._demote_owner(options["owner_email"], restaurant, platform)
        if owner:
            self.stdout.write(self.style.SUCCESS(f"Restaurant owner: {owner.email}"))

        staff_count = self._backfill_staff(restaurant, exclude_ids={platform.id})
        customer_count = self._backfill_customers(restaurant, exclude_ids={platform.id})
        self.stdout.write(
            f"Backfilled staff memberships: {staff_count}, "
            f"customer memberships: {customer_count}"
        )

        # Platform admin must never have a restaurant membership
        removed = RestaurantMembership.objects.filter(user=platform).delete()[0]
        if removed:
            self.stdout.write(
                self.style.WARNING(
                    f"Removed {removed} membership(s) from platform admin"
                )
            )

        self.stdout.write(self.style.SUCCESS("Multitenancy cutover complete."))

    def _ensure_platform_admin(self, email: str, password: str) -> User:
        email = email.lower().strip()
        legacy_email = os.environ.get(
            "PLATFORM_ADMIN_LEGACY_EMAIL", "platform@foodieslounge.com"
        ).lower().strip()
        if legacy_email and legacy_email != email:
            legacy = User.objects.filter(email__iexact=legacy_email).first()
            if legacy and not User.objects.filter(email__iexact=email).exists():
                legacy.email = email
                legacy.save(update_fields=["email"])
                self.stdout.write(f"Renamed platform admin {legacy_email} → {email}")

        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "role": User.Role.PLATFORM_ADMIN,
                "is_staff": True,
                "is_superuser": True,
                "is_active": True,
            },
        )
        user.role = User.Role.PLATFORM_ADMIN
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.set_password(password)
        user.save()
        RestaurantMembership.objects.filter(user=user).delete()
        if created:
            self.stdout.write(f"Created platform admin {email}")
        return user

    def _demote_owner(self, email: str, restaurant, platform: User):
        email = (email or "").lower().strip()
        if not email or email == platform.email.lower():
            self.stdout.write(
                self.style.WARNING(
                    "Owner email missing or same as platform admin — skipping demote."
                )
            )
            return None

        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            user = User.objects.create_user(
                email=email,
                password=os.environ.get("RESTAURANT_OWNER_PASSWORD", "FoodiesAdmin123!"),
                role=User.Role.ADMIN,
                is_staff=False,
                is_superuser=False,
            )
            StaffProfile.objects.get_or_create(
                user=user, defaults={"full_name": "Restaurant Owner"}
            )
            self.stdout.write(f"Created restaurant owner {email}")
        else:
            user.role = User.Role.ADMIN
            user.is_superuser = False
            # Keep Django admin access optional; ops use API
            user.is_staff = False
            user.save(update_fields=["role", "is_superuser", "is_staff", "updated_at"])

        RestaurantMembership.objects.update_or_create(
            user=user,
            restaurant=restaurant,
            defaults={
                "role": RestaurantMembership.Role.OWNER,
                "is_active": True,
            },
        )
        StaffProfile.objects.get_or_create(
            user=user,
            defaults={
                "full_name": email.split("@")[0],
                "staff_role": StaffProfile.StaffRole.ADMIN,
            },
        )
        return user

    def _backfill_staff(self, restaurant, *, exclude_ids: set[int]) -> int:
        count = 0
        qs = User.objects.filter(role__in=[User.Role.ADMIN, User.Role.STAFF]).exclude(
            id__in=exclude_ids
        )
        for user in qs:
            staff = getattr(user, "staff_profile", None)
            staff_role = getattr(staff, "staff_role", None) if staff else None
            if staff_role == StaffProfile.StaffRole.KITCHEN:
                role = RestaurantMembership.Role.KITCHEN
            elif staff_role == StaffProfile.StaffRole.DELIVERY:
                role = RestaurantMembership.Role.DELIVERY
            elif user.role == User.Role.ADMIN:
                # Prefer owner only for the dedicated owner; others → admin
                existing = RestaurantMembership.objects.filter(
                    user=user, restaurant=restaurant
                ).first()
                if existing and existing.role == RestaurantMembership.Role.OWNER:
                    continue
                role = RestaurantMembership.Role.ADMIN
            else:
                role = RestaurantMembership.Role.ADMIN

            _, created = RestaurantMembership.objects.get_or_create(
                user=user,
                restaurant=restaurant,
                defaults={"role": role, "is_active": True},
            )
            if created:
                count += 1
            if user.is_superuser and user.role != User.Role.PLATFORM_ADMIN:
                user.is_superuser = False
                user.is_staff = False
                user.save(update_fields=["is_superuser", "is_staff", "updated_at"])
        return count

    def _backfill_customers(self, restaurant, *, exclude_ids: set[int]) -> int:
        count = 0
        customer_ids = set(
            Order.objects.filter(restaurant=restaurant).values_list(
                "customer_id", flat=True
            )
        )
        customer_ids.update(
            CustomerProfile.objects.values_list("user_id", flat=True)
        )
        customer_ids.update(
            User.objects.filter(role=User.Role.CUSTOMER).values_list("id", flat=True)
        )
        customer_ids -= exclude_ids

        for user_id in customer_ids:
            user = User.objects.filter(pk=user_id).first()
            if user is None or user.role == User.Role.PLATFORM_ADMIN:
                continue
            # Don't overwrite staff/owner memberships with customer
            if RestaurantMembership.objects.filter(
                user=user,
                restaurant=restaurant,
                role__in=[
                    RestaurantMembership.Role.OWNER,
                    RestaurantMembership.Role.ADMIN,
                    RestaurantMembership.Role.KITCHEN,
                    RestaurantMembership.Role.DELIVERY,
                ],
            ).exists():
                continue
            _, created = RestaurantMembership.objects.get_or_create(
                user=user,
                restaurant=restaurant,
                defaults={
                    "role": RestaurantMembership.Role.CUSTOMER,
                    "is_active": True,
                },
            )
            if created:
                count += 1
        return count

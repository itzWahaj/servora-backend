"""
Smoke test: provision a second restaurant via the same logic as the platform API
and assert Foodie's Lounge owner cannot see its data.
"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify

from apps.accounts.models import RestaurantMembership, StaffProfile
from apps.accounts.tenancy import active_memberships
from apps.menu.models import Category
from apps.orders.models import Order
from apps.restaurant.models import Restaurant

User = get_user_model()


class Command(BaseCommand):
    help = "Create a throwaway second tenant and verify membership isolation."

    def add_arguments(self, parser):
        parser.add_argument("--slug", default="isolation-test-bistro")
        parser.add_argument(
            "--keep",
            action="store_true",
            help="Do not delete the test tenant after the check",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        fl = Restaurant.objects.filter(slug="foodies-lounge").first()
        if fl is None:
            raise CommandError("foodies-lounge restaurant missing — run setup_multitenancy first")

        owner = (
            RestaurantMembership.objects.filter(
                restaurant=fl, role=RestaurantMembership.Role.OWNER, is_active=True
            )
            .select_related("user")
            .first()
        )
        if owner is None:
            raise CommandError("No Foodie's Lounge owner membership found")

        platform = User.objects.filter(role=User.Role.PLATFORM_ADMIN).first()
        if platform is None:
            raise CommandError("No platform_admin user — run setup_multitenancy first")

        if active_memberships(platform).exists():
            raise CommandError("Platform admin must have zero restaurant memberships")

        slug = slugify(options["slug"]) or "isolation-test-bistro"
        other_email = f"owner@{slug}.test"

        restaurant, _ = Restaurant.objects.get_or_create(
            slug=slug,
            defaults={
                "name": "Isolation Test Bistro",
                "address": "Test Address",
                "phone": "03000000000",
            },
        )
        other_owner, created = User.objects.get_or_create(
            email=other_email,
            defaults={
                "role": User.Role.ADMIN,
                "is_staff": False,
                "is_superuser": False,
            },
        )
        if created:
            other_owner.set_password("TestOwner123!")
            other_owner.save()
            StaffProfile.objects.get_or_create(
                user=other_owner, defaults={"full_name": "Test Owner"}
            )

        RestaurantMembership.objects.update_or_create(
            user=other_owner,
            restaurant=restaurant,
            defaults={"role": RestaurantMembership.Role.OWNER, "is_active": True},
        )

        Category.objects.get_or_create(
            restaurant=restaurant,
            slug="test-cat",
            defaults={"name": "Test Category", "sort_order": 1},
        )

        fl_owner_ids = set(
            active_memberships(owner.user).values_list("restaurant_id", flat=True)
        )
        if restaurant.id in fl_owner_ids:
            raise CommandError("FL owner incorrectly has membership on test restaurant")

        other_ids = set(
            active_memberships(other_owner).values_list("restaurant_id", flat=True)
        )
        if fl.id in other_ids and other_owner.id != owner.user_id:
            # other owner should not see FL unless same user
            if RestaurantMembership.objects.filter(
                user=other_owner, restaurant=fl
            ).exists():
                raise CommandError("Test owner unexpectedly linked to Foodie's Lounge")

        fl_orders = Order.objects.filter(restaurant=fl).count()
        other_orders = Order.objects.filter(restaurant=restaurant).count()
        fl_cats = Category.objects.filter(restaurant=fl).count()
        other_cats = Category.objects.filter(restaurant=restaurant).count()

        self.stdout.write(
            f"FL orders={fl_orders} cats={fl_cats}; "
            f"test orders={other_orders} cats={other_cats}"
        )
        self.stdout.write(
            self.style.SUCCESS(
                "Isolation OK: platform has no memberships; "
                "FL owner cannot access test tenant membership."
            )
        )

        if options["keep"]:
            self.stdout.write(f"Kept test restaurant slug={slug}")
            return

        Restaurant.objects.filter(pk=restaurant.pk).delete()
        if created:
            other_owner.delete()
        self.stdout.write("Cleaned up test tenant.")

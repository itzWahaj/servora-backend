"""
Remove customer memberships for a restaurant (and orphan users if safe).

Use after inspect_restaurant_customers to clean the Platform "Customers" KPI.

Examples:
  # Memberships with no CustomerProfile (won't show in owner directory)
  python manage.py purge_customer_memberships foodies-lounge --no-profile --dry-run
  python manage.py purge_customer_memberships foodies-lounge --no-profile --yes

  # Memberships with zero orders at this restaurant
  python manage.py purge_customer_memberships foodies-lounge --no-orders --yes

  # Both
  python manage.py purge_customer_memberships foodies-lounge --no-profile --no-orders --yes
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count, Q

from apps.accounts.models import CustomerProfile, RestaurantMembership
from apps.orders.models import Order
from apps.restaurant.models import Restaurant

User = get_user_model()


class Command(BaseCommand):
    help = "Purge customer memberships for a restaurant by filter."

    def add_arguments(self, parser):
        parser.add_argument("restaurant", help="Restaurant id or slug")
        parser.add_argument(
            "--no-profile",
            action="store_true",
            help="Only memberships whose user has no CustomerProfile",
        )
        parser.add_argument(
            "--no-orders",
            action="store_true",
            help="Only memberships with 0 orders at this restaurant",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="List matches without deleting",
        )
        parser.add_argument(
            "--yes",
            action="store_true",
            help="Confirm deletion",
        )
        parser.add_argument(
            "--delete-orphan-users",
            action="store_true",
            help="Also delete users who end up with no memberships left",
        )

    def handle(self, *args, **options):
        if not options["no_profile"] and not options["no_orders"]:
            raise CommandError("Pass at least one of --no-profile / --no-orders")

        key = options["restaurant"]
        if str(key).isdigit():
            restaurant = Restaurant.objects.filter(pk=int(key)).first()
        else:
            restaurant = Restaurant.objects.filter(slug=key).first()
        if not restaurant:
            raise CommandError(f"Restaurant not found: {key}")

        ms = list(
            RestaurantMembership.objects.filter(
                restaurant=restaurant,
                role=RestaurantMembership.Role.CUSTOMER,
                is_active=True,
            ).select_related("user")
        )

        matches = []
        for m in ms:
            user = m.user
            has_profile = CustomerProfile.objects.filter(user=user).exists()
            orders = Order.objects.filter(
                restaurant=restaurant, customer=user
            ).count()
            # Combine filters with AND when both are set
            if options["no_profile"] and has_profile:
                continue
            if options["no_orders"] and orders > 0:
                continue
            matches.append((m, user, has_profile, orders))

        self.stdout.write(
            f"{restaurant.name}: {len(matches)} membership(s) match filters "
            f"(of {len(ms)} customer memberships)."
        )
        for m, user, has_profile, orders in matches[:40]:
            self.stdout.write(
                f"  • membership={m.id} user={user.id} {user.email} "
                f"profile={has_profile} orders={orders}"
            )
        if len(matches) > 40:
            self.stdout.write(f"  … and {len(matches) - 40} more")

        if options["dry_run"]:
            self.stdout.write(self.style.WARNING("Dry run — nothing deleted."))
            return
        if not options["yes"]:
            raise CommandError("Refusing to delete without --yes (or use --dry-run).")

        user_ids = {user.id for _, user, _, _ in matches}
        deleted_ms, _ = RestaurantMembership.objects.filter(
            id__in=[m.id for m, *_ in matches]
        ).delete()
        self.stdout.write(self.style.SUCCESS(f"Removed membership rows: {deleted_ms}"))

        if options["delete_orphan_users"]:
            orphans = (
                User.objects.filter(id__in=user_ids, role=User.Role.CUSTOMER)
                .annotate(mcount=Count("memberships"))
                .filter(mcount=0)
                .exclude(Q(is_superuser=True) | Q(role=User.Role.PLATFORM_ADMIN))
            )
            n = orphans.count()
            orphans.delete()
            self.stdout.write(self.style.SUCCESS(f"Deleted orphan customer users: {n}"))

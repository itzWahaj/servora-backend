"""
Show what Platform "Customers" KPI is counting for a restaurant.

  python manage.py inspect_restaurant_customers foodies-lounge
  python manage.py inspect_restaurant_customers 1
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import CustomerProfile, RestaurantMembership
from apps.orders.models import Order
from apps.restaurant.models import Restaurant

User = get_user_model()


class Command(BaseCommand):
    help = "Break down customer memberships for a restaurant (Platform KPI)."

    def add_arguments(self, parser):
        parser.add_argument(
            "restaurant",
            help="Restaurant id or slug (e.g. 1 or foodies-lounge)",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=30,
            help="How many sample emails to print (default 30)",
        )

    def handle(self, *args, **options):
        key = options["restaurant"]
        if str(key).isdigit():
            restaurant = Restaurant.objects.filter(pk=int(key)).first()
        else:
            restaurant = Restaurant.objects.filter(slug=key).first()
        if not restaurant:
            raise CommandError(f"Restaurant not found: {key}")

        ms = RestaurantMembership.objects.filter(
            restaurant=restaurant,
            role=RestaurantMembership.Role.CUSTOMER,
            is_active=True,
        ).select_related("user")
        total = ms.count()
        with_profile = 0
        without_profile = 0
        with_orders = 0
        guestish = 0
        samples = []

        for m in ms:
            user = m.user
            has_profile = CustomerProfile.objects.filter(user=user).exists()
            orders = Order.objects.filter(
                restaurant=restaurant, customer=user
            ).count()
            email = (user.email or "").lower()
            is_guestish = (
                email.endswith("@guest.local")
                or email.endswith("@guest.foodieslounge.local")
                or email.startswith("guest_")
            )
            if has_profile:
                with_profile += 1
            else:
                without_profile += 1
            if orders:
                with_orders += 1
            if is_guestish:
                guestish += 1
            samples.append(
                {
                    "id": user.id,
                    "email": user.email,
                    "phone": user.phone or "",
                    "profile": has_profile,
                    "orders": orders,
                    "guestish": is_guestish,
                }
            )

        self.stdout.write(self.style.NOTICE(f"Restaurant: {restaurant.name} (#{restaurant.id})"))
        self.stdout.write(f"Active customer memberships (Platform KPI): {total}")
        self.stdout.write(f"  With CustomerProfile (directory-eligible): {with_profile}")
        self.stdout.write(f"  Without CustomerProfile:                 {without_profile}")
        self.stdout.write(f"  With ≥1 order at this restaurant:        {with_orders}")
        self.stdout.write(f"  Guest-style emails:                      {guestish}")
        self.stdout.write("")
        self.stdout.write("Samples:")
        for row in samples[: options["limit"]]:
            flags = []
            if row["guestish"]:
                flags.append("guest")
            if not row["profile"]:
                flags.append("no-profile")
            if row["orders"] == 0:
                flags.append("no-orders")
            flag_s = f" [{', '.join(flags)}]" if flags else ""
            self.stdout.write(
                f"  • id={row['id']}  {row['email']}  "
                f"orders={row['orders']}{flag_s}"
            )
        if total > options["limit"]:
            self.stdout.write(f"  … and {total - options['limit']} more")

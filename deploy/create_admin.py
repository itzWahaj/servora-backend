"""
Legacy script — now creates the Foodie's Lounge *restaurant owner*,
not the platform super-admin.

Prefer:
  python manage.py setup_multitenancy

Platform admin:
  python manage.py shell < deploy/create_platform_admin.py
"""

import os

from django.contrib.auth import get_user_model

from apps.accounts.models import RestaurantMembership, StaffProfile
from apps.menu.catalog import get_or_create_restaurant

User = get_user_model()

email = os.environ.get("RESTAURANT_OWNER_EMAIL", "admin@foodieslounge.com")
password = os.environ.get("RESTAURANT_OWNER_PASSWORD", "FoodiesAdmin123!")

user, created = User.objects.get_or_create(
    email=email,
    defaults={
        "role": User.Role.ADMIN,
        "is_staff": False,
        "is_superuser": False,
    },
)
user.set_password(password)
user.role = User.Role.ADMIN
user.is_staff = False
user.is_superuser = False
user.save()

StaffProfile.objects.get_or_create(
    user=user,
    defaults={"full_name": "Restaurant Owner", "staff_role": StaffProfile.StaffRole.ADMIN},
)

restaurant = get_or_create_restaurant()
RestaurantMembership.objects.update_or_create(
    user=user,
    restaurant=restaurant,
    defaults={"role": RestaurantMembership.Role.OWNER, "is_active": True},
)
print("created" if created else "updated", user.email, "owner of", restaurant.slug)

"""
Create / update the platform super-admin (separate from any restaurant).

Usage (on server):
  cd /var/www/foodies_lounge_backend && source venv/bin/activate
  python manage.py shell < deploy/create_platform_admin.py

Or prefer:
  python manage.py setup_multitenancy
"""

import os

from django.contrib.auth import get_user_model

from apps.accounts.models import RestaurantMembership

User = get_user_model()

email = os.environ.get("PLATFORM_ADMIN_EMAIL", "platform@foodieslounge.com")
password = os.environ.get("PLATFORM_ADMIN_PASSWORD", "PlatformAdmin123!")

user, created = User.objects.get_or_create(
    email=email,
    defaults={
        "role": User.Role.PLATFORM_ADMIN,
        "is_staff": True,
        "is_superuser": True,
    },
)
user.role = User.Role.PLATFORM_ADMIN
user.is_staff = True
user.is_superuser = True
user.set_password(password)
user.save()
RestaurantMembership.objects.filter(user=user).delete()
print("created" if created else "updated", user.email, "role=", user.role)

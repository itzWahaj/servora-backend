import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")
django.setup()

from django.contrib.auth import get_user_model

User = get_user_model()
u = User.objects.filter(email="admin@foodieslounge.com").first()
if not u:
    print("missing admin user")
else:
    u.role = "admin"
    u.is_staff = True
    u.is_superuser = True
    u.save(update_fields=["role", "is_staff", "is_superuser"])
    print("ok", u.email, u.role, u.is_staff)

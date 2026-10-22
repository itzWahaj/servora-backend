from django.contrib.auth import get_user_model

User = get_user_model()
email = "admin@foodieslounge.com"
user, created = User.objects.get_or_create(
    email=email,
    defaults={
        "is_staff": True,
        "is_superuser": True,
    },
)
user.set_password("FoodiesAdmin123!")
user.is_staff = True
user.is_superuser = True
user.save()
print("created" if created else "updated", user.email)

"""Stable walk-in customer user per restaurant for staff-placed dine-in orders."""

from __future__ import annotations

from django.contrib.auth import get_user_model

from apps.accounts.models import CustomerProfile, RestaurantMembership

User = get_user_model()


def get_or_create_walk_in_customer(restaurant) -> User:
    email = f"walkin+{restaurant.slug}@guest.servora.local"
    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        user = User.objects.create_user(
            email=email,
            password=User.objects.make_random_password(),
            role=User.Role.CUSTOMER,
            is_active=True,
            is_staff=False,
            is_superuser=False,
        )
        # Unusable password — staff place orders on their behalf
        user.set_unusable_password()
        user.save(update_fields=["password"])
        CustomerProfile.objects.get_or_create(
            user=user,
            defaults={"full_name": f"Walk-in · {restaurant.name}"},
        )
    else:
        CustomerProfile.objects.get_or_create(
            user=user,
            defaults={"full_name": f"Walk-in · {restaurant.name}"},
        )

    RestaurantMembership.objects.update_or_create(
        user=user,
        restaurant=restaurant,
        defaults={
            "role": RestaurantMembership.Role.CUSTOMER,
            "is_active": True,
        },
    )
    return user

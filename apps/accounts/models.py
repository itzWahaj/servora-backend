from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models

from .managers import UserManager


class User(AbstractBaseUser, PermissionsMixin):
    """
    Custom user model using email as the primary identifier.

    Global roles:
    - platform_admin: provisions restaurants (no tenant membership)
    - customer / admin / staff: thin global labels; restaurant access is via
      RestaurantMembership
    """

    class Role(models.TextChoices):
        PLATFORM_ADMIN = "platform_admin", "Platform Admin"
        CUSTOMER = "customer", "Customer"
        ADMIN = "admin", "Admin"
        STAFF = "staff", "Staff"

    email = models.EmailField(unique=True, db_index=True)
    phone = models.CharField(max_length=20, unique=True, blank=True, null=True, db_index=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CUSTOMER)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"
        ordering = ["-created_at"]

    def __str__(self):
        return self.email

    @property
    def is_platform_admin(self):
        return self.role == self.Role.PLATFORM_ADMIN

    @property
    def is_admin_user(self):
        return self.role == self.Role.ADMIN

    @property
    def is_customer(self):
        return self.role == self.Role.CUSTOMER


class CustomerProfile(models.Model):
    """Extended profile for customer users."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="customer_profile")
    full_name = models.CharField(max_length=150)
    avatar_url = models.URLField(blank=True, default="")
    date_of_birth = models.DateField(blank=True, null=True)
    loyalty_points = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.full_name} ({self.user.email})"

    def loyalty_tier_for(self, restaurant_id=None):
        """Tier from delivered-order count, optionally scoped to a restaurant."""
        from apps.orders.models import Order

        qs = Order.objects.filter(
            customer=self.user, status=Order.Status.DELIVERED
        )
        if restaurant_id is not None:
            qs = qs.filter(restaurant_id=restaurant_id)
        delivered = qs.count()
        if delivered >= 20:
            return "VIP Gold"
        if delivered >= 10:
            return "Platinum"
        if delivered >= 3:
            return "Silver"
        return "Member"

    @property
    def loyalty_tier(self):
        """Tier from delivered-order count across all restaurants."""
        return self.loyalty_tier_for()

    def award_order_points(self, order_total):
        """+1 point per Rs. 100 of delivered order total."""
        from decimal import Decimal

        pts = int(Decimal(str(order_total)) // 100)
        if pts > 0:
            self.loyalty_points += pts
            self.save(update_fields=["loyalty_points"])
        return pts


class FavoriteItem(models.Model):
    """Customer saved / favourited menu items."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="favorites")
    menu_item = models.ForeignKey(
        "menu.MenuItem",
        on_delete=models.CASCADE,
        related_name="favorited_by",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "menu_item")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user.email} ♥ {self.menu_item_id}"


class LoyaltyReward(models.Model):
    """
    Per-restaurant reward meal / perk redeemable with loyalty points.
    """

    restaurant = models.ForeignKey(
        "restaurant.Restaurant",
        on_delete=models.CASCADE,
        related_name="loyalty_rewards",
    )
    menu_item = models.ForeignKey(
        "menu.MenuItem",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loyalty_rewards",
        help_text="Optional linked menu item fulfilled as a free pickup order",
    )
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True, default="")
    points_cost = models.PositiveIntegerField()
    image_url = models.URLField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "points_cost", "title"]
        indexes = [
            models.Index(fields=["restaurant", "is_active"]),
        ]

    def __str__(self):
        return f"{self.title} ({self.points_cost} pts) @ {self.restaurant_id}"


class LoyaltyRedemption(models.Model):
    """Record of a customer redeeming a loyalty reward."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="loyalty_redemptions",
    )
    reward = models.ForeignKey(
        LoyaltyReward,
        on_delete=models.PROTECT,
        related_name="redemptions",
    )
    restaurant = models.ForeignKey(
        "restaurant.Restaurant",
        on_delete=models.CASCADE,
        related_name="loyalty_redemptions",
    )
    points_spent = models.PositiveIntegerField()
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loyalty_redemptions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user_id} → {self.reward_id} ({self.points_spent} pts)"


class StaffProfile(models.Model):

    """Extended profile for staff/admin users."""

    class StaffRole(models.TextChoices):
        ADMIN = "admin", "Admin"
        KITCHEN = "kitchen", "Kitchen"
        WAITER = "waiter", "Waiter"
        DELIVERY = "delivery", "Delivery"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="staff_profile")
    full_name = models.CharField(max_length=150)
    staff_role = models.CharField(max_length=10, choices=StaffRole.choices, default=StaffRole.ADMIN)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.full_name} ({self.get_staff_role_display()})"


class Address(models.Model):
    """Delivery addresses for customers."""

    class Label(models.TextChoices):
        HOME = "home", "Home"
        WORK = "work", "Work"
        OTHER = "other", "Other"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="addresses")
    label = models.CharField(max_length=10, choices=Label.choices, default=Label.HOME)
    address_line_1 = models.CharField(max_length=255)
    address_line_2 = models.CharField(max_length=255, blank=True, default="")
    city = models.CharField(max_length=100, default="Lahore")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "addresses"
        ordering = ["-is_default", "-created_at"]

    def __str__(self):
        return f"{self.get_label_display()}: {self.address_line_1}"

    def save(self, *args, **kwargs):
        # Ensure only one default address per user
        if self.is_default:
            Address.objects.filter(user=self.user, is_default=True).update(is_default=False)
        super().save(*args, **kwargs)


class DevicePushToken(models.Model):
    """
    Expo / FCM push token for a signed-in user.
    Upserted by the mobile app via POST /api/accounts/devices/.
    """

    class Platform(models.TextChoices):
        IOS = "ios", "iOS"
        ANDROID = "android", "Android"
        WEB = "web", "Web"
        UNKNOWN = "unknown", "Unknown"

    class Provider(models.TextChoices):
        EXPO = "expo", "Expo"
        FCM = "fcm", "FCM"
        APNS = "apns", "APNs"

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="device_tokens",
    )
    token = models.CharField(max_length=255, db_index=True)
    platform = models.CharField(
        max_length=16,
        choices=Platform.choices,
        default=Platform.UNKNOWN,
    )
    provider = models.CharField(
        max_length=16,
        choices=Provider.choices,
        default=Provider.EXPO,
    )
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-last_seen_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "token"],
                name="uniq_user_device_token",
            ),
        ]
        indexes = [
            models.Index(fields=["token", "is_active"]),
        ]

    def __str__(self):
        return f"{self.user_id}:{self.provider}:{self.token[:18]}"


class RestaurantMembership(models.Model):
    """
    Links a user to a restaurant with a tenant role.
    Platform admins intentionally have no memberships.
    """

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        ADMIN = "admin", "Admin"
        KITCHEN = "kitchen", "Kitchen"
        WAITER = "waiter", "Waiter"
        DELIVERY = "delivery", "Delivery"
        CUSTOMER = "customer", "Customer"

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    restaurant = models.ForeignKey(
        "restaurant.Restaurant",
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "restaurant")
        ordering = ["restaurant_id", "role"]
        indexes = [
            models.Index(fields=["restaurant", "role"]),
            models.Index(fields=["user", "is_active"]),
        ]

    def __str__(self):
        return f"{self.user.email} @ {self.restaurant_id} ({self.role})"

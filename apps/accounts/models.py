from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models

from .managers import UserManager


class User(AbstractBaseUser, PermissionsMixin):
    """
    Custom user model using email as the primary identifier.
    Supports three roles: customer, admin, and staff.
    """

    class Role(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        ADMIN = "admin", "Admin"
        STAFF = "staff", "Staff"

    email = models.EmailField(unique=True, db_index=True)
    phone = models.CharField(max_length=20, unique=True, blank=True, null=True, db_index=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.CUSTOMER)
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

    @property
    def loyalty_tier(self):
        """Tier from delivered-order count (synced via loyalty_points / orders)."""
        from apps.orders.models import Order

        delivered = Order.objects.filter(
            customer=self.user, status=Order.Status.DELIVERED
        ).count()
        if delivered >= 20:
            return "VIP Gold"
        if delivered >= 10:
            return "Platinum"
        if delivered >= 3:
            return "Silver"
        return "Member"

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


class StaffProfile(models.Model):
    """Extended profile for staff/admin users."""

    class StaffRole(models.TextChoices):
        ADMIN = "admin", "Admin"
        KITCHEN = "kitchen", "Kitchen"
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

from django.db import models


class Restaurant(models.Model):
    """
    Tenant restaurant profile — settings, delivery config, operating hours.
    Each row is an isolated white-label tenant.
    """

    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True, default="")
    phone = models.CharField(max_length=64, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    address = models.CharField(max_length=500, blank=True, default="")
    website = models.URLField(
        blank=True,
        default="",
        help_text="Official website (optional)",
    )
    facebook_url = models.URLField(
        blank=True,
        default="",
        help_text="Official Facebook page",
    )
    instagram_url = models.URLField(
        blank=True,
        default="",
        help_text="Official Instagram profile",
    )
    maps_url = models.URLField(
        blank=True,
        default="",
        help_text="Google Maps location link",
    )
    logo_url = models.URLField(blank=True, default="")
    cover_image_url = models.URLField(blank=True, default="")

    # Per-tenant Android guest app (white-label APK / store listing)
    android_apk_url = models.URLField(
        max_length=500,
        blank=True,
        default="",
        help_text="Direct APK download or Play Store URL for this restaurant only",
    )
    android_app_version = models.CharField(
        max_length=32,
        blank=True,
        default="",
        help_text="Displayed version string, e.g. 1.2.0",
    )
    android_package_name = models.CharField(
        max_length=200,
        blank=True,
        default="",
        help_text="Android applicationId, e.g. com.servora.foodieslounge",
    )

    # Operating hours stored as JSON:
    # {"monday": {"open": "09:00", "close": "23:00"}, "tuesday": {...}, ...}
    operating_hours = models.JSONField(default=dict, blank=True)

    # Delivery settings
    is_active = models.BooleanField(default=True)
    is_accepting_orders = models.BooleanField(default=True)
    delivery_fee = models.DecimalField(max_digits=8, decimal_places=2, default=100)
    min_order_amount = models.DecimalField(max_digits=8, decimal_places=2, default=500)
    delivery_radius_km = models.PositiveIntegerField(default=8)
    estimated_delivery_minutes = models.PositiveIntegerField(default=35)
    # PRA (Punjab): cash / standard restaurant rate 16%; digital payments 8%
    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=0.16,
        help_text="Cash / standard sales tax rate (PRA Punjab restaurant: 16%)",
    )
    digital_tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=0.08,
        help_text="Digital payment sales tax rate (card/wallet/QR: 8% PRA)",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Voucher(models.Model):
    """
    Per-restaurant promo code.
    Validated by POST /api/vouchers/validate/ and applied on order create.
    """

    class DiscountType(models.TextChoices):
        FIXED = "fixed", "Fixed amount"
        PERCENT = "percent", "Percent off"

    restaurant = models.ForeignKey(
        Restaurant,
        on_delete=models.CASCADE,
        related_name="vouchers",
    )
    code = models.CharField(max_length=40)
    description = models.CharField(max_length=200, blank=True, default="")
    discount_type = models.CharField(
        max_length=10,
        choices=DiscountType.choices,
        default=DiscountType.FIXED,
    )
    discount_value = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="PKR amount for fixed; 0–100 for percent",
    )
    max_discount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Cap for percent discounts (PKR)",
    )
    min_subtotal = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )
    max_uses = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Null = unlimited redemptions",
    )
    uses_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    allow_guests = models.BooleanField(
        default=True,
        help_text="Guest / walk-up checkout can redeem",
    )
    allow_customers = models.BooleanField(
        default=True,
        help_text="Signed-in customers with a real account can redeem",
    )
    valid_from = models.DateTimeField(null=True, blank=True)
    valid_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["restaurant", "code"],
                name="uniq_restaurant_voucher_code",
            ),
        ]
        indexes = [
            models.Index(fields=["restaurant", "is_active"]),
        ]

    def __str__(self):
        return f"{self.code} @ {self.restaurant_id}"

    def save(self, *args, **kwargs):
        if self.code:
            self.code = self.code.strip().upper()
        super().save(*args, **kwargs)


class RestaurantTable(models.Model):
    """Dine-in table / seat label for waiter POS (optional on orders)."""

    restaurant = models.ForeignKey(
        Restaurant,
        on_delete=models.CASCADE,
        related_name="tables",
    )
    label = models.CharField(max_length=40)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "label"]
        unique_together = ("restaurant", "label")
        indexes = [
            models.Index(fields=["restaurant", "is_active"]),
        ]

    def __str__(self):
        return f"{self.restaurant_id}:{self.label}"


class PlatformAuditLog(models.Model):
    """Immutable trail of platform-admin actions across tenants."""

    class Action(models.TextChoices):
        RESTAURANT_CREATED = "restaurant_created", "Restaurant created"
        RESTAURANT_UPDATED = "restaurant_updated", "Restaurant updated"
        RESTAURANT_ENABLED = "restaurant_enabled", "Restaurant enabled"
        RESTAURANT_DISABLED = "restaurant_disabled", "Restaurant disabled"
        ORDERS_PAUSED = "orders_paused", "Orders paused"
        ORDERS_RESUMED = "orders_resumed", "Orders resumed"
        OWNER_ASSIGNED = "owner_assigned", "Owner assigned"
        OWNER_PASSWORD_RESET = "owner_password_reset", "Owner password reset"

    actor = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="platform_audit_logs",
    )
    restaurant = models.ForeignKey(
        Restaurant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="platform_audit_logs",
    )
    action = models.CharField(max_length=40, choices=Action.choices)
    summary = models.CharField(max_length=255)
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} @ {self.created_at:%Y-%m-%d %H:%M}"

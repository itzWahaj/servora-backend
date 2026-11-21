from django.db import models


class Payment(models.Model):
    """Payment record linked to an order."""

    class Method(models.TextChoices):
        COD = "cod", "Cash on Delivery"
        JAZZCASH = "jazzcash", "JazzCash"
        EASYPAISA = "easypaisa", "EasyPaisa"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"

    order = models.OneToOneField(
        "orders.Order",
        on_delete=models.CASCADE,
        related_name="payment",
    )
    method = models.CharField(max_length=15, choices=Method.choices)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    transaction_id = models.CharField(max_length=255, blank=True, default="")
    gateway_response = models.JSONField(default=dict, blank=True)
    paid_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"Payment #{self.id} — {self.get_method_display()} — "
            f"{self.get_status_display()}"
        )


class RestaurantPaymentSettings(models.Model):
    """
    Per-tenant JazzCash / EasyPaisa merchant credentials.
    COD needs no credentials. Stripe is not supported.
    """

    restaurant = models.OneToOneField(
        "restaurant.Restaurant",
        on_delete=models.CASCADE,
        related_name="payment_settings",
    )

    jazzcash_enabled = models.BooleanField(default=False)
    jazzcash_merchant_id = models.CharField(max_length=100, blank=True, default="")
    jazzcash_password = models.CharField(max_length=255, blank=True, default="")
    jazzcash_integrity_salt = models.CharField(max_length=255, blank=True, default="")

    easypaisa_enabled = models.BooleanField(default=False)
    easypaisa_store_id = models.CharField(max_length=100, blank=True, default="")
    easypaisa_hash_key = models.CharField(max_length=255, blank=True, default="")

    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "restaurant payment settings"

    def __str__(self):
        return f"Payment settings — {self.restaurant}"

    @property
    def jazzcash_configured(self) -> bool:
        return bool(
            self.jazzcash_merchant_id.strip()
            and self.jazzcash_password.strip()
            and self.jazzcash_integrity_salt.strip()
        )

    @property
    def easypaisa_configured(self) -> bool:
        return bool(
            self.easypaisa_store_id.strip() and self.easypaisa_hash_key.strip()
        )

    def available_methods(self) -> list[str]:
        methods = [Payment.Method.COD]
        if self.jazzcash_enabled and self.jazzcash_configured:
            methods.append(Payment.Method.JAZZCASH)
        if self.easypaisa_enabled and self.easypaisa_configured:
            methods.append(Payment.Method.EASYPAISA)
        return methods

    def method_ready(self, method: str) -> bool:
        if method == Payment.Method.COD:
            return True
        if method == Payment.Method.JAZZCASH:
            return self.jazzcash_enabled and self.jazzcash_configured
        if method == Payment.Method.EASYPAISA:
            return self.easypaisa_enabled and self.easypaisa_configured
        return False


def get_payment_settings(restaurant) -> RestaurantPaymentSettings:
    settings, _ = RestaurantPaymentSettings.objects.select_related(
        "restaurant"
    ).get_or_create(restaurant=restaurant)
    if settings.restaurant_id and getattr(settings, "restaurant", None) is None:
        settings.restaurant = restaurant
    return settings

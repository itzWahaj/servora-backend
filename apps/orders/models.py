import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Order(models.Model):
    """
    Customer order with full status lifecycle.
    Stores snapshot prices so historical orders stay accurate.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        PREPARING = "preparing", "Preparing"
        READY = "ready", "Ready for Pickup/Delivery"
        OUT_FOR_DELIVERY = "out_for_delivery", "Out for Delivery"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    class OrderType(models.TextChoices):
        DELIVERY = "delivery", "Delivery"
        PICKUP = "pickup", "Pickup"
        DINE_IN = "dine_in", "Dine-in"

    # Core fields
    order_number = models.CharField(max_length=20, unique=True, db_index=True, editable=False)
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="orders",
    )
    restaurant = models.ForeignKey(
        "restaurant.Restaurant",
        on_delete=models.CASCADE,
        related_name="orders",
    )
    delivery_address = models.ForeignKey(
        "accounts.Address",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    table = models.ForeignKey(
        "restaurant.RestaurantTable",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    table_label = models.CharField(
        max_length=40,
        blank=True,
        default="",
        help_text="Snapshot of table label at order time",
    )
    placed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders_placed",
        help_text="Staff user who placed a dine-in / counter order",
    )
    rider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="delivery_orders",
        help_text="Assigned delivery staff for this order",
    )
    rider_latitude = models.DecimalField(
        max_digits=9, decimal_places=6, blank=True, null=True
    )
    rider_longitude = models.DecimalField(
        max_digits=9, decimal_places=6, blank=True, null=True
    )
    rider_location_updated_at = models.DateTimeField(blank=True, null=True)

    # Status & type
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    order_type = models.CharField(max_length=10, choices=OrderType.choices, default=OrderType.DELIVERY)

    # Financial snapshot
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    delivery_fee = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    tip_amount = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    voucher_code = models.CharField(max_length=40, blank=True, default="")

    # Notes
    special_instructions = models.TextField(blank=True, default="")
    loyalty_points_awarded = models.PositiveIntegerField(default=0)

    # Timestamps
    estimated_delivery = models.DateTimeField(blank=True, null=True)
    placed_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(blank=True, null=True)
    preparing_at = models.DateTimeField(blank=True, null=True)
    ready_at = models.DateTimeField(blank=True, null=True)
    delivered_at = models.DateTimeField(blank=True, null=True)
    cancelled_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-placed_at"]
        indexes = [
            models.Index(fields=["customer", "-placed_at"]),
            models.Index(fields=["restaurant", "status"]),
        ]

    def __str__(self):
        return f"Order #{self.order_number} — {self.get_status_display()}"

    def save(self, *args, **kwargs):
        if not self.order_number:
            self.order_number = self._generate_order_number()
        super().save(*args, **kwargs)

    @staticmethod
    def _generate_order_number():
        """Generate a short, readable order number like 'ORD-A3F8B2'."""
        return f"ORD-{uuid.uuid4().hex[:6].upper()}"

    def update_status(self, new_status):
        """Update status and set corresponding timestamp."""
        previous = self.status
        self.status = new_status
        now = timezone.now()
        timestamp_map = {
            self.Status.CONFIRMED: "confirmed_at",
            self.Status.PREPARING: "preparing_at",
            self.Status.READY: "ready_at",
            self.Status.DELIVERED: "delivered_at",
            self.Status.CANCELLED: "cancelled_at",
        }
        if field := timestamp_map.get(new_status):
            setattr(self, field, now)
        self.save()

        # Award loyalty once when order first reaches delivered
        if (
            new_status == self.Status.DELIVERED
            and previous != self.Status.DELIVERED
            and self.loyalty_points_awarded == 0
        ):
            self._award_loyalty()

    def _award_loyalty(self):
        profile = getattr(self.customer, "customer_profile", None)
        if not profile:
            return
        pts = profile.award_order_points(self.total)
        if pts:
            self.loyalty_points_awarded = pts
            self.save(update_fields=["loyalty_points_awarded"])

    def tax_rate_for_payment(self, payment_method: str | None = None):
        """Cash / COD → restaurant tax_rate; digital wallets → digital_tax_rate."""
        method = (payment_method or "").strip().lower()
        if method and method != "cod":
            return self.restaurant.digital_tax_rate
        return self.restaurant.tax_rate

    def calculate_totals(self, payment_method: str | None = None):
        """Recalculate order totals from items (includes tip)."""
        self.subtotal = sum(item.total_price for item in self.items.all())
        if payment_method is None:
            from apps.payments.models import Payment

            try:
                payment_method = self.payment.method
            except Payment.DoesNotExist:
                payment_method = None
        rate = self.tax_rate_for_payment(payment_method)
        self.tax_amount = self.subtotal * rate
        self.total = (
            self.subtotal
            + self.delivery_fee
            + self.tax_amount
            + self.tip_amount
            - self.discount_amount
        )
        self.save(update_fields=["subtotal", "tax_amount", "total"])


class OrderRating(models.Model):
    """Customer rating after delivery / pickup."""

    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="rating")
    score = models.PositiveSmallIntegerField()  # 1–5
    comment = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Rating {self.score}★ for {self.order.order_number}"


class OrderItem(models.Model):
    """
    Individual item in an order.
    Stores name and price as snapshots at order time.
    """

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    menu_item = models.ForeignKey(
        "menu.MenuItem",
        on_delete=models.SET_NULL,
        null=True,
        related_name="order_items",
    )
    # Snapshot fields — frozen at order time
    item_name = models.CharField(max_length=200)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)
    total_price = models.DecimalField(max_digits=10, decimal_places=2)
    notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.quantity}x {self.item_name}"

    def save(self, *args, **kwargs):
        # Calculate total including modifier adjustments
        modifier_total = sum(
            mod.price_adjustment for mod in self.modifiers.all()
        ) if self.pk else 0
        self.total_price = (self.unit_price + modifier_total) * self.quantity
        super().save(*args, **kwargs)


class OrderItemModifier(models.Model):
    """
    Modifier selected for an order item.
    Snapshot of modifier at order time.
    """

    order_item = models.ForeignKey(OrderItem, on_delete=models.CASCADE, related_name="modifiers")
    item_modifier = models.ForeignKey(
        "menu.ItemModifier",
        on_delete=models.SET_NULL,
        null=True,
    )
    # Snapshot fields
    modifier_name = models.CharField(max_length=200)
    group_name = models.CharField(max_length=100)
    price_adjustment = models.DecimalField(max_digits=8, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.group_name}: {self.modifier_name}"

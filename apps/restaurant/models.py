from django.db import models


class Restaurant(models.Model):
    """
    Restaurant profile — settings, delivery config, operating hours.
    For an MVP this is a single-restaurant app, but the model supports multi-tenant.
    """

    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True, default="")
    phone = models.CharField(
        max_length=64,
        default="+92 322 6700396 / +92 332 1600507",
    )
    email = models.EmailField(blank=True, default="thefoodieslounge1@gmail.com")
    address = models.CharField(
        max_length=500,
        default="Main D Ground Near Baba Tikka, Faisalabad, Pakistan, 38000",
    )
    website = models.URLField(
        blank=True,
        default="",
        help_text="Official website (optional)",
    )
    facebook_url = models.URLField(
        blank=True,
        default="https://www.facebook.com/thefoodieslounge/",
        help_text="Official Facebook page",
    )
    instagram_url = models.URLField(
        blank=True,
        default="https://www.instagram.com/thefoodieslounge/",
        help_text="Official Instagram profile",
    )
    maps_url = models.URLField(
        blank=True,
        default="https://maps.app.goo.gl/ftQdHcoZFtX1iciy5",
        help_text="Google Maps location link",
    )
    logo_url = models.URLField(blank=True, default="")
    cover_image_url = models.URLField(blank=True, default="")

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

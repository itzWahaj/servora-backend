from django.contrib.postgres.indexes import GinIndex
from django.db import models


class Category(models.Model):
    """Menu category (e.g. Burgers, Drinks, Desserts)."""

    restaurant = models.ForeignKey(
        "restaurant.Restaurant",
        on_delete=models.CASCADE,
        related_name="categories",
    )
    name = models.CharField(max_length=100)
    slug = models.SlugField()
    description = models.TextField(blank=True, default="")
    image = models.ImageField(upload_to="categories/", blank=True, null=True)
    image_url = models.URLField(blank=True, default="", help_text="External image URL (e.g. Unsplash)")
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "categories"
        ordering = ["sort_order", "name"]
        unique_together = [("restaurant", "slug")]

    def __str__(self):
        return self.name

    @property
    def active_items_count(self):
        return self.items.filter(is_available=True).count()


class MenuItem(models.Model):
    """Individual menu item within a category."""

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="items",
    )
    name = models.CharField(max_length=200, db_index=True)
    slug = models.SlugField()
    description = models.TextField(blank=True, default="")
    price = models.DecimalField(max_digits=10, decimal_places=2)
    image = models.ImageField(upload_to="menu_items/", blank=True, null=True)
    image_url = models.URLField(blank=True, default="", help_text="External image URL (e.g. Unsplash)")

    # Availability & display
    is_available = models.BooleanField(default=True)
    is_featured = models.BooleanField(default=False)
    prep_time_minutes = models.PositiveIntegerField(default=15)
    sort_order = models.PositiveIntegerField(default=0)

    # Extra metadata
    allergens = models.JSONField(default=list, blank=True, help_text="List of allergens")
    tags = models.JSONField(default=list, blank=True, help_text='e.g. ["spicy", "vegetarian", "bestseller"]')
    calories = models.PositiveIntegerField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "name"]
        unique_together = [("category", "slug")]
        indexes = [
            # pg_trgm GIN index for fast fuzzy search on name
            GinIndex(
                name="menu_item_name_trgm_idx",
                fields=["name"],
                opclasses=["gin_trgm_ops"],
            ),
        ]

    def __str__(self):
        return f"{self.name} — PKR {self.price}"

    @property
    def restaurant(self):
        return self.category.restaurant


class ItemModifier(models.Model):
    """
    Modifier options for menu items (sizes, extras, sauces, etc.).
    Grouped by group_name — e.g. "Size" group has "Regular", "Large";
    "Extras" group has "Extra Cheese", "Bacon".
    """

    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.CASCADE,
        related_name="modifiers",
    )
    group_name = models.CharField(max_length=100, help_text='e.g. "Size", "Extras", "Sauce"')
    name = models.CharField(max_length=100, help_text='e.g. "Large", "Extra Cheese", "BBQ Sauce"')
    price_adjustment = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=0,
        help_text="Price added/subtracted when this modifier is selected",
    )
    is_default = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    max_selections = models.PositiveIntegerField(
        default=1,
        help_text="Max items selectable in this group (1 = radio, >1 = checkboxes)",
    )
    is_available = models.BooleanField(default=True)

    class Meta:
        ordering = ["group_name", "sort_order"]

    def __str__(self):
        price_str = f" (+PKR {self.price_adjustment})" if self.price_adjustment else ""
        return f"{self.group_name}: {self.name}{price_str}"


class MenuItemImage(models.Model):
    """Additional images for menu items (gallery)."""

    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField(upload_to="menu_items/gallery/")
    is_primary = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-is_primary", "sort_order"]

    def __str__(self):
        return f"Image for {self.menu_item.name}"

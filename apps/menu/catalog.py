"""
Shared catalog helpers — flat {categories, menuItems, updatedAt} format
used by admin panel and mobile app.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.restaurant.models import Restaurant

from .models import Category, ItemModifier, MenuItem
from .serializers import CategorySerializer, MenuItemSerializer


DEFAULT_RESTAURANT = {
    "name": "The Foodie's Lounge",
    "slug": "foodies-lounge",
    "description": "Fast food restaurant in Faisalabad — burgers, pizza, fries & more.",
    "phone": "+92 322 6700396 / +92 332 1600507",
    "email": "thefoodieslounge1@gmail.com",
    "address": "Main D Ground Near Baba Tikka, Faisalabad, Pakistan, 38000",
    "website": "https://www.facebook.com/thefoodieslounge/",
    "delivery_fee": 150,
    "min_order_amount": 500,
    "delivery_radius_km": 8,
    "tax_rate": 0.16,
    "digital_tax_rate": 0.08,
    "estimated_delivery_minutes": 25,
    "operating_hours": {
        "Monday": {"open": "12:00", "close": "03:00", "is_closed": False},
        "Tuesday": {"open": "12:00", "close": "03:00", "is_closed": False},
        "Wednesday": {"open": "12:00", "close": "03:00", "is_closed": False},
        "Thursday": {"open": "12:00", "close": "03:00", "is_closed": False},
        "Friday": {"open": "12:00", "close": "03:00", "is_closed": False},
        "Saturday": {"open": "12:00", "close": "03:00", "is_closed": False},
        "Sunday": {"open": "12:00", "close": "03:00", "is_closed": False},
    },
}


def get_or_create_restaurant() -> Restaurant:
    restaurant, created = Restaurant.objects.get_or_create(
        slug=DEFAULT_RESTAURANT["slug"],
        defaults=DEFAULT_RESTAURANT,
    )
    if not created:
        # Keep contact details in sync with brand defaults when empty-ish
        updates = {}
        for key in ("phone", "email", "address", "website", "name"):
            if not getattr(restaurant, key):
                updates[key] = DEFAULT_RESTAURANT[key]
        if updates:
            for k, v in updates.items():
                setattr(restaurant, k, v)
            restaurant.save(update_fields=list(updates.keys()) + ["updated_at"])
    return restaurant


def _unique_slug(base: str, existing: set[str], fallback: str) -> str:
    slug = slugify(base) or slugify(fallback) or "item"
    candidate = slug
    n = 2
    while candidate in existing:
        candidate = f"{slug}-{n}"
        n += 1
    existing.add(candidate)
    return candidate


def build_catalog_response(restaurant: Restaurant | None = None, *, include_unavailable: bool = True, request=None):
    categories = Category.objects.filter(is_active=True).order_by("sort_order", "name")
    items = (
        MenuItem.objects.select_related("category")
        .prefetch_related("modifiers")
        .filter(category__is_active=True)
        .order_by("sort_order", "name")
    )
    if restaurant is not None:
        categories = categories.filter(restaurant=restaurant)
        items = items.filter(category__restaurant=restaurant)
    if not include_unavailable:
        items = items.filter(is_available=True)

    ctx = {"request": request}
    return {
        "categories": CategorySerializer(categories, many=True, context=ctx).data,
        "menuItems": MenuItemSerializer(items, many=True, context=ctx).data,
        "updatedAt": timezone.now().isoformat(),
    }


@transaction.atomic
def sync_catalog(categories_data: list, menu_items_data: list, restaurant: Restaurant | None = None) -> dict:
    """
    Replace the restaurant menu from a flat catalog payload.
    Preserves client IDs when provided so admin/mobile stay in sync.
    """
    restaurant = restaurant or get_or_create_restaurant()

    # Wipe existing menu for this restaurant (cascade deletes items/modifiers)
    Category.objects.filter(restaurant=restaurant).delete()

    used_cat_slugs: set[str] = set()
    category_id_map: dict[int, Category] = {}  # payload id -> Category

    for sort_idx, cat in enumerate(categories_data):
        payload_id = cat.get("id")
        name = (cat.get("name") or "").strip() or f"Category {sort_idx + 1}"
        slug = _unique_slug(cat.get("slug") or name, used_cat_slugs, f"cat-{sort_idx}")
        kwargs = {
            "restaurant": restaurant,
            "name": name,
            "slug": slug,
            "description": cat.get("description") or "",
            "image_url": cat.get("image_url") or "",
            "sort_order": cat.get("sort_order", sort_idx + 1),
            "is_active": cat.get("is_active", True),
        }
        if payload_id is not None:
            obj = Category(id=int(payload_id), **kwargs)
            obj.save(force_insert=True)
        else:
            obj = Category.objects.create(**kwargs)
        category_id_map[int(cat.get("id") or obj.id)] = obj
        # Also map by object id for items that already point at new ids
        category_id_map[obj.id] = obj

    used_item_slugs: dict[int, set[str]] = {c.id: set() for c in category_id_map.values()}

    for sort_idx, item in enumerate(menu_items_data):
        cat_payload_id = item.get("category_id")
        category = category_id_map.get(int(cat_payload_id)) if cat_payload_id is not None else None
        if category is None:
            # Fallback: match by category_name
            cat_name = (item.get("category_name") or "").strip().lower()
            category = next(
                (c for c in category_id_map.values() if c.name.lower() == cat_name),
                None,
            )
        if category is None:
            continue

        name = (item.get("name") or "").strip() or f"Item {sort_idx + 1}"
        slug = _unique_slug(
            item.get("slug") or name,
            used_item_slugs[category.id],
            f"item-{sort_idx}",
        )
        kwargs = {
            "category": category,
            "name": name,
            "slug": slug,
            "description": item.get("description") or "",
            "price": item.get("price") or 0,
            "image_url": item.get("image_url") or "",
            "is_available": item.get("is_available", True),
            "is_featured": item.get("is_featured", False),
            "prep_time_minutes": item.get("prep_time_minutes") or 15,
            "sort_order": item.get("sort_order", sort_idx + 1),
            "allergens": item.get("allergens") or [],
            "tags": item.get("tags") or [],
            "calories": item.get("calories"),
        }
        payload_id = item.get("id")
        if payload_id is not None:
            menu_item = MenuItem(id=int(payload_id), **kwargs)
            menu_item.save(force_insert=True)
        else:
            menu_item = MenuItem.objects.create(**kwargs)

        modifiers = item.get("modifiers") or []
        for m_idx, mod in enumerate(modifiers):
            ItemModifier.objects.create(
                menu_item=menu_item,
                group_name=mod.get("group_name") or "Options",
                name=mod.get("name") or f"Option {m_idx + 1}",
                price_adjustment=mod.get("price_adjustment") or 0,
                is_default=bool(mod.get("is_default", False)),
                sort_order=mod.get("sort_order", m_idx + 1),
                max_selections=mod.get("max_selections") or 1,
                is_available=mod.get("is_available", True),
            )

    # Reset Postgres sequences so future auto-ids don't collide
    from django.db import connection

    with connection.cursor() as cursor:
        for table in ("menu_category", "menu_menuitem", "menu_itemmodifier"):
            cursor.execute(
                f"""
                SELECT setval(
                    pg_get_serial_sequence(%s, 'id'),
                    COALESCE((SELECT MAX(id) FROM {table}), 1)
                )
                """,
                [table],
            )

    return build_catalog_response(restaurant, include_unavailable=True)

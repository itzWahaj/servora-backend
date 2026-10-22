"""
Seed The Foodie's Lounge restaurant + full menu into Postgres.

Usage:
  python manage.py seed_menu
  python manage.py seed_menu --catalog path/to/menu-catalog.json
"""

from __future__ import annotations

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.menu.catalog import get_or_create_restaurant, sync_catalog
from apps.menu.models import Category, MenuItem


class Command(BaseCommand):
    help = "Seed restaurant profile and menu catalog into PostgreSQL"

    def add_arguments(self, parser):
        parser.add_argument(
            "--catalog",
            type=str,
            default="",
            help="Path to menu-catalog.json (defaults to frontend admin data file)",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Re-seed even if menu items already exist",
        )

    def handle(self, *args, **options):
        catalog_path = self._resolve_catalog_path(options["catalog"])
        if not catalog_path.exists():
            raise CommandError(f"Catalog file not found: {catalog_path}")

        restaurant = get_or_create_restaurant()
        existing = MenuItem.objects.filter(category__restaurant=restaurant).count()
        if existing and not options["force"]:
            self.stdout.write(
                self.style.WARNING(
                    f"Restaurant already has {existing} menu items. "
                    "Use --force to replace."
                )
            )
            return

        with catalog_path.open(encoding="utf-8") as f:
            data = json.load(f)

        categories = data.get("categories") or []
        menu_items = data.get("menuItems") or []
        if not categories or not menu_items:
            raise CommandError("Catalog must include categories and menuItems arrays")

        result = sync_catalog(categories, menu_items, restaurant=restaurant)
        cat_count = Category.objects.filter(restaurant=restaurant).count()
        item_count = MenuItem.objects.filter(category__restaurant=restaurant).count()

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded '{restaurant.name}' — {cat_count} categories, "
                f"{item_count} items (updatedAt={result.get('updatedAt')})"
            )
        )
        self.stdout.write(f"  Catalog source: {catalog_path}")

    def _resolve_catalog_path(self, override: str) -> Path:
        if override:
            return Path(override).expanduser().resolve()

        # Prefer frontend admin shared catalog
        candidates = [
            settings.BASE_DIR.parent / "frontend" / "admin" / "data" / "menu-catalog.json",
            settings.BASE_DIR / "apps" / "menu" / "fixtures" / "menu_catalog.json",
        ]
        for path in candidates:
            if path.exists():
                return path
        return candidates[0]

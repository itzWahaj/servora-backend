"""
Build JazzCash / EasyPaisa return URLs from PUBLIC_BASE_URL.

Optional full override via JAZZCASH_RETURN_URL / EASYPAISA_RETURN_URL.
Otherwise: {PUBLIC_BASE_URL}/api/payments/{gateway}/callback/?restaurant={slug}
"""

from __future__ import annotations

import os
from urllib.parse import urlencode

from django.conf import settings


def api_public_origin() -> str:
    origin = (getattr(settings, "PUBLIC_BASE_URL", None) or "").rstrip("/")
    if origin:
        return origin
    # Local DX fallback when PUBLIC_BASE_URL is unset
    return (os.getenv("PUBLIC_BASE_URL") or "http://127.0.0.1:8000").rstrip("/")


def payment_return_url(gateway: str, restaurant_slug: str = "") -> str:
    """
    gateway: "jazzcash" | "easypaisa"
    """
    gateway = gateway.strip().lower()
    override_key = (
        "JAZZCASH_RETURN_URL" if gateway == "jazzcash" else "EASYPAISA_RETURN_URL"
    )
    override = (os.getenv(override_key) or "").strip()
    # Treat localhost overrides as unset in production-style configs that still
    # have old .env.example values — prefer PUBLIC_BASE_URL when set.
    public = api_public_origin()
    if override and "localhost" not in override and "127.0.0.1" not in override:
        base = override.rstrip("/")
        if restaurant_slug and "restaurant=" not in base:
            sep = "&" if "?" in base else "?"
            return f"{base}{sep}{urlencode({'restaurant': restaurant_slug})}"
        return override if override.endswith("/") or "?" in override else f"{base}/"

    path = f"/api/payments/{gateway}/callback/"
    query = urlencode({"restaurant": restaurant_slug}) if restaurant_slug else ""
    if query:
        return f"{public}{path}?{query}"
    return f"{public}{path}"

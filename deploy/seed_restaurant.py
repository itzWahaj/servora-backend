from decimal import Decimal

from apps.menu.catalog import get_or_create_restaurant

r = get_or_create_restaurant()
r.delivery_fee = Decimal("100.00")
r.min_order_amount = Decimal("500.00")
r.delivery_radius_km = 8
r.tax_rate = Decimal("0.1600")
r.digital_tax_rate = Decimal("0.0800")
r.estimated_delivery_minutes = 35
r.facebook_url = "https://www.facebook.com/thefoodieslounge/"
r.instagram_url = "https://www.instagram.com/thefoodieslounge/"
r.maps_url = "https://maps.app.goo.gl/ftQdHcoZFtX1iciy5"
r.operating_hours = {
    "Monday": {"open": "12:00", "close": "23:30", "is_closed": False},
    "Tuesday": {"open": "12:00", "close": "23:30", "is_closed": False},
    "Wednesday": {"open": "12:00", "close": "23:30", "is_closed": False},
    "Thursday": {"open": "12:00", "close": "23:30", "is_closed": False},
    "Friday": {"open": "12:00", "close": "00:30", "is_closed": False},
    "Saturday": {"open": "12:00", "close": "00:30", "is_closed": False},
    "Sunday": {"open": "13:00", "close": "23:00", "is_closed": False},
}
r.save()
print(r.id, r.name, r.delivery_fee)

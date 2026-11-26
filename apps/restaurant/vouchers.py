"""
Voucher lookup + discount calculation shared by validate + order create.

Scope rule: every voucher is owned by one restaurant. Lookup always filters
by restaurant_id, so the same code string can exist at multiple tenants
without leaking discounts across restaurants.
"""

from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import Voucher


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def is_guest_account(user) -> bool:
    """
    Guest checkout uses synthetic emails; real customers have normal accounts.
    Anonymous browsers count as guests for promo display.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return True
    email = (getattr(user, "email", None) or "").strip().lower()
    return (
        email.endswith("@guest.local")
        or email.endswith("@guest.foodieslounge.local")
        or email.startswith("guest_")
    )


def get_active_voucher(restaurant_id: int, code: str) -> Voucher | None:
    cleaned = (code or "").strip().upper()
    if not cleaned:
        return None
    return (
        Voucher.objects.filter(
            restaurant_id=restaurant_id,
            code__iexact=cleaned,
            is_active=True,
        )
        .first()
    )


def live_vouchers_queryset(restaurant_id: int, *, for_guest: bool | None = None):
    """
    Active, in-window, not exhausted vouchers for promo display.
    When for_guest is set, limit to vouchers enabled for that audience.
    """
    from django.db.models import F, Q

    now = timezone.now()
    qs = (
        Voucher.objects.filter(
            restaurant_id=restaurant_id,
            is_active=True,
        )
        .filter(Q(valid_from__isnull=True) | Q(valid_from__lte=now))
        .filter(Q(valid_until__isnull=True) | Q(valid_until__gte=now))
        .filter(Q(max_uses__isnull=True) | Q(uses_count__lt=F("max_uses")))
    )
    if for_guest is True:
        qs = qs.filter(allow_guests=True)
    elif for_guest is False:
        qs = qs.filter(allow_customers=True)
    return qs.order_by("-created_at")


def compute_discount(voucher: Voucher, subtotal) -> Decimal:
    sub = _money(subtotal)
    if voucher.discount_type == Voucher.DiscountType.PERCENT:
        raw = sub * (_money(voucher.discount_value) / Decimal("100"))
        if voucher.max_discount is not None:
            raw = min(raw, _money(voucher.max_discount))
    else:
        raw = _money(voucher.discount_value)
    return max(Decimal("0.00"), min(raw, sub))


def validate_voucher_for_subtotal(
    *,
    restaurant_id: int,
    code: str,
    subtotal,
    user=None,
) -> tuple[Voucher, Decimal]:
    """
    Returns (voucher, discount_amount) or raises ValidationError.
    """
    voucher = get_active_voucher(restaurant_id, code)
    if not voucher:
        raise ValidationError({"code": "No active voucher matches that code."})

    now = timezone.now()
    if voucher.valid_from and now < voucher.valid_from:
        raise ValidationError({"code": "This voucher is not valid yet."})
    if voucher.valid_until and now > voucher.valid_until:
        raise ValidationError({"code": "This voucher has expired."})
    if voucher.max_uses is not None and voucher.uses_count >= voucher.max_uses:
        raise ValidationError({"code": "This voucher has reached its usage limit."})

    guest = is_guest_account(user)
    if guest and not voucher.allow_guests:
        raise ValidationError(
            {"code": "This voucher is only for signed-in customers."}
        )
    if not guest and not voucher.allow_customers:
        raise ValidationError(
            {"code": "This voucher is only for guest checkout."}
        )

    sub = _money(subtotal)
    if sub < _money(voucher.min_subtotal):
        raise ValidationError(
            {
                "code": (
                    f"Minimum subtotal for this voucher is "
                    f"Rs. {_money(voucher.min_subtotal)}."
                )
            }
        )

    discount = compute_discount(voucher, sub)
    if discount <= 0:
        raise ValidationError({"code": "This voucher does not apply a discount."})
    return voucher, discount

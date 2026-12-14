"""Order lifecycle, tax selection, and totals."""

from decimal import Decimal

import pytest

from apps.orders.models import Order, OrderItem
from apps.payments.models import Payment


@pytest.mark.django_db
def test_order_number_auto_generated(order):
    assert order.order_number.startswith("ORD-")
    assert len(order.order_number) == 10


@pytest.mark.django_db
def test_tax_rate_cod_uses_restaurant_tax(order, restaurant):
    assert order.tax_rate_for_payment("cod") == restaurant.tax_rate
    assert order.tax_rate_for_payment(None) == restaurant.tax_rate
    assert order.tax_rate_for_payment("") == restaurant.tax_rate


@pytest.mark.django_db
def test_tax_rate_digital_uses_digital_tax(order, restaurant):
    assert order.tax_rate_for_payment("jazzcash") == restaurant.digital_tax_rate
    assert order.tax_rate_for_payment("easypaisa") == restaurant.digital_tax_rate
    assert (
        order.tax_rate_for_payment("jazzcash_transfer") == restaurant.digital_tax_rate
    )


def _q(value):
    return Decimal(str(value)).quantize(Decimal("0.01"))


@pytest.mark.django_db
def test_calculate_totals_cod(order):
    order.calculate_totals(payment_method="cod")
    order.refresh_from_db()
    # subtotal 1000, tax 16%, delivery 100 → 1000 + 160 + 100 = 1260
    assert _q(order.subtotal) == Decimal("1000.00")
    assert _q(order.tax_amount) == Decimal("160.00")
    assert _q(order.total) == Decimal("1260.00")


@pytest.mark.django_db
def test_calculate_totals_digital_tax(order):
    order.calculate_totals(payment_method="jazzcash")
    order.refresh_from_db()
    # subtotal 1000, digital tax 8%, delivery 100 → 1000 + 80 + 100 = 1180
    assert _q(order.tax_amount) == Decimal("80.00")
    assert _q(order.total) == Decimal("1180.00")


@pytest.mark.django_db
def test_calculate_totals_applies_discount_and_tip(order):
    order.discount_amount = Decimal("50.00")
    order.tip_amount = Decimal("25.00")
    order.save(update_fields=["discount_amount", "tip_amount"])
    order.calculate_totals(payment_method="cod")
    order.refresh_from_db()
    # 1000 + 100 + 160 + 25 - 50 = 1235
    assert _q(order.total) == Decimal("1235.00")


@pytest.mark.django_db
def test_update_status_sets_timestamps(order):
    assert order.confirmed_at is None
    order.update_status(Order.Status.CONFIRMED)
    order.refresh_from_db()
    assert order.status == Order.Status.CONFIRMED
    assert order.confirmed_at is not None

    order.update_status(Order.Status.PREPARING)
    order.refresh_from_db()
    assert order.preparing_at is not None

    order.update_status(Order.Status.READY)
    order.refresh_from_db()
    assert order.ready_at is not None


@pytest.mark.django_db
def test_order_item_line_total(order):
    item = order.items.get()
    assert item.quantity == 2
    assert item.unit_price == Decimal("500.00")
    assert item.total_price == Decimal("1000.00")


@pytest.mark.django_db
def test_payment_linked_settles_pending_until_confirm(order):
    payment = Payment.objects.create(
        order=order,
        method=Payment.Method.COD,
        status=Payment.Status.PENDING,
        amount=Decimal("1260.00"),
        transaction_id="COD-TEST01",
    )
    assert payment.status == Payment.Status.PENDING
    assert order.payment.method == Payment.Method.COD

"""Payment gateways, till methods, and COD flow."""

from decimal import Decimal

import pytest

from apps.payments.gateways.cod import CODGateway
from apps.payments.models import Payment, RestaurantPaymentSettings, get_payment_settings
from apps.restaurant.vouchers import compute_discount, validate_voucher_for_subtotal
from rest_framework.exceptions import ValidationError


@pytest.mark.django_db
def test_cod_gateway_initiate_returns_pending_style_payload(order):
    gateway = CODGateway()
    result = gateway.initiate_payment(order, Decimal("500.00"))
    assert result["success"] is True
    assert result["redirect_url"] is None
    assert str(result["transaction_id"]).startswith("COD-")


@pytest.mark.django_db
def test_cod_gateway_verify_stays_pending():
    gateway = CODGateway()
    result = gateway.verify_payment("COD-ABCDEF12")
    assert result["success"] is True
    assert result["status"] == "pending"


@pytest.mark.django_db
def test_available_methods_always_includes_cod(payment_settings):
    methods = payment_settings.available_methods()
    assert Payment.Method.COD in methods
    assert Payment.Method.JAZZCASH in methods
    assert Payment.Method.JAZZCASH_TRANSFER in methods


@pytest.mark.django_db
def test_available_methods_hides_unconfigured_easypaisa(payment_settings):
    payment_settings.easypaisa_enabled = True
    payment_settings.easypaisa_store_id = ""
    payment_settings.save()
    methods = payment_settings.available_methods()
    assert Payment.Method.EASYPAISA not in methods


@pytest.mark.django_db
def test_method_ready_cod_always_true(payment_settings):
    assert payment_settings.method_ready(Payment.Method.COD) is True
    assert payment_settings.method_ready(Payment.Method.JAZZCASH) is True
    assert payment_settings.method_ready(Payment.Method.EASYPAISA) is False


@pytest.mark.django_db
def test_transfer_details_jazzcash(payment_settings):
    details = payment_settings.transfer_details(Payment.Method.JAZZCASH_TRANSFER)
    assert details is not None
    assert details["account_number"] == "03001234567"
    assert details["label"] == "JazzCash"


@pytest.mark.django_db
def test_payment_is_transfer_property(order):
    p = Payment.objects.create(
        order=order,
        method=Payment.Method.JAZZCASH_TRANSFER,
        status=Payment.Status.PENDING,
        amount=Decimal("100.00"),
    )
    assert p.is_transfer is True
    p.method = Payment.Method.COD
    assert p.is_transfer is False


@pytest.mark.django_db
def test_get_payment_settings_creates_defaults(restaurant):
    settings = get_payment_settings(restaurant)
    assert settings.restaurant_id == restaurant.id
    assert Payment.Method.COD in settings.available_methods()


@pytest.mark.django_db
def test_percent_voucher_discount_capped(percent_voucher):
    # 20% of 2000 = 400, but max_discount 300
    discount = compute_discount(percent_voucher, Decimal("2000.00"))
    assert discount == Decimal("300.00")


@pytest.mark.django_db
def test_percent_voucher_validate_ok(restaurant, percent_voucher):
    voucher, discount = validate_voucher_for_subtotal(
        restaurant_id=restaurant.id,
        code="foodie20",
        subtotal=Decimal("1000.00"),
    )
    assert voucher.code == "FOODIE20"
    assert discount == Decimal("200.00")


@pytest.mark.django_db
def test_voucher_inactive_rejected(restaurant, percent_voucher):
    percent_voucher.is_active = False
    percent_voucher.save(update_fields=["is_active"])
    with pytest.raises(ValidationError):
        validate_voucher_for_subtotal(
            restaurant_id=restaurant.id,
            code="FOODIE20",
            subtotal=Decimal("1000.00"),
        )

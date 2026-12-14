import pytest
from decimal import Decimal

from django.contrib.auth import get_user_model

from apps.payments.models import Payment, RestaurantPaymentSettings
from apps.restaurant.models import Restaurant, Voucher


User = get_user_model()


@pytest.fixture
def restaurant(db):
    return Restaurant.objects.create(
        name="Test Lounge",
        slug="test-lounge",
        phone="+92 300 0000000",
        email="ops@test.local",
        address="Lahore",
        tax_rate=Decimal("0.1600"),
        digital_tax_rate=Decimal("0.0800"),
        delivery_fee=Decimal("100.00"),
        min_order_amount=Decimal("500.00"),
    )


@pytest.fixture
def customer(db):
    return User.objects.create_user(
        email="customer@test.local",
        password="testpass123",
        role=User.Role.CUSTOMER,
    )


@pytest.fixture
def order(db, restaurant, customer):
    from apps.orders.models import Order, OrderItem

    order = Order.objects.create(
        customer=customer,
        restaurant=restaurant,
        order_type=Order.OrderType.DELIVERY,
        delivery_fee=Decimal("100.00"),
        tip_amount=Decimal("0.00"),
        discount_amount=Decimal("0.00"),
    )
    OrderItem.objects.create(
        order=order,
        item_name="Burger",
        unit_price=Decimal("500.00"),
        quantity=2,
        total_price=Decimal("1000.00"),
    )
    return order


@pytest.fixture
def payment_settings(db, restaurant):
    return RestaurantPaymentSettings.objects.create(
        restaurant=restaurant,
        jazzcash_enabled=True,
        jazzcash_merchant_id="JC1",
        jazzcash_password="secret",
        jazzcash_integrity_salt="salt",
        jazzcash_transfer_enabled=True,
        jazzcash_account_number="03001234567",
        jazzcash_account_title="Test Lounge",
    )


@pytest.fixture
def percent_voucher(db, restaurant):
    return Voucher.objects.create(
        restaurant=restaurant,
        code="FOODIE20",
        description="20% off",
        discount_type=Voucher.DiscountType.PERCENT,
        discount_value=Decimal("20.00"),
        max_discount=Decimal("300.00"),
        min_subtotal=Decimal("0"),
        is_active=True,
        allow_guests=True,
        allow_customers=True,
    )

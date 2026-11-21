"""
EasyPaisa payment gateway integration.
Docs: https://easypay.easypaisa.com.pk/
Store credentials come from RestaurantPaymentSettings; API URLs from env.
"""

import hashlib
import os
from datetime import datetime

from apps.payments.callback_urls import payment_return_url

from .base import BasePaymentGateway


class EasyPaisaGateway(BasePaymentGateway):
    """EasyPaisa Mobile Account payment gateway."""

    def __init__(self, payment_settings):
        self.store_id = (payment_settings.easypaisa_store_id or "").strip()
        self.hash_key = (payment_settings.easypaisa_hash_key or "").strip()
        self.base_url = os.getenv(
            "EASYPAISA_API_URL",
            "https://easypay.easypaisa.com.pk/easypay/Index.jsf",
        )
        slug = ""
        restaurant = getattr(payment_settings, "restaurant", None)
        if restaurant is not None:
            slug = getattr(restaurant, "slug", "") or ""
        self.return_url = payment_return_url("easypaisa", slug)

    def initiate_payment(self, order, amount, **kwargs):
        txn_ref = f"EP-{order.order_number}"
        amount_str = f"{amount:.2f}"
        expiry = datetime.now().strftime("%Y%m%d %H%M%S")

        hash_string = f"{self.store_id}{amount_str}{txn_ref}{expiry}{self.hash_key}"
        hash_value = hashlib.md5(hash_string.encode()).hexdigest()

        payload = {
            "storeId": self.store_id,
            "amount": amount_str,
            "orderRefNum": txn_ref,
            "expiryDate": expiry,
            "merchantHashedReq": hash_value,
            "autoRedirect": "1",
            "paymentMethod": "MA_PAYMENT_METHOD",
            "postBackURL": self.return_url,
        }

        try:
            return {
                "success": True,
                "transaction_id": txn_ref,
                "redirect_url": (
                    f"{self.base_url}?{'&'.join(f'{k}={v}' for k, v in payload.items())}"
                ),
                "message": "Redirect to EasyPaisa for payment.",
                "gateway_response": payload,
            }
        except Exception as e:
            return {
                "success": False,
                "transaction_id": txn_ref,
                "redirect_url": None,
                "message": str(e),
            }

    def verify_payment(self, transaction_id, **kwargs):
        return {
            "success": True,
            "status": "pending",
            "gateway_response": {},
        }

    def refund_payment(self, transaction_id, amount, **kwargs):
        return {
            "success": False,
            "message": "EasyPaisa refunds must be processed via merchant portal.",
        }

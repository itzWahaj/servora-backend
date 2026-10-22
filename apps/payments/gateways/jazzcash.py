"""
JazzCash payment gateway integration.
Docs: https://sandbox.jazzcash.com.pk/
"""

import hashlib
import hmac
import os
from datetime import datetime

import requests

from .base import BasePaymentGateway


class JazzCashGateway(BasePaymentGateway):
    """JazzCash Mobile Wallet / Card payment gateway."""

    def __init__(self):
        self.merchant_id = os.getenv("JAZZCASH_MERCHANT_ID", "")
        self.password = os.getenv("JAZZCASH_PASSWORD", "")
        self.integrity_salt = os.getenv("JAZZCASH_INTEGRITY_SALT", "")
        self.base_url = os.getenv(
            "JAZZCASH_API_URL",
            "https://sandbox.jazzcash.com.pk/ApplicationAPI/API/Payment/DoTransaction",
        )
        self.return_url = os.getenv("JAZZCASH_RETURN_URL", "")

    def _generate_hash(self, data_string: str) -> str:
        """Generate HMAC SHA256 hash for request integrity."""
        return hmac.new(
            self.integrity_salt.encode(),
            data_string.encode(),
            hashlib.sha256,
        ).hexdigest()

    def initiate_payment(self, order, amount, **kwargs):
        txn_ref = f"JC-{order.order_number}"
        txn_datetime = datetime.now().strftime("%Y%m%d%H%M%S")
        amount_str = str(int(amount * 100))  # Amount in paisa

        payload = {
            "pp_MerchantID": self.merchant_id,
            "pp_Password": self.password,
            "pp_TxnRefNo": txn_ref,
            "pp_Amount": amount_str,
            "pp_TxnCurrency": "PKR",
            "pp_TxnDateTime": txn_datetime,
            "pp_BillReference": order.order_number,
            "pp_Description": f"Order {order.order_number}",
            "pp_TxnType": "MWALLET",
            "pp_ReturnURL": self.return_url,
        }

        # Hash for integrity
        hash_string = "&".join(
            f"{v}" for k, v in sorted(payload.items()) if v
        )
        payload["pp_SecureHash"] = self._generate_hash(hash_string)

        try:
            response = requests.post(self.base_url, data=payload, timeout=30)
            result = response.json()
            return {
                "success": result.get("pp_ResponseCode") == "000",
                "transaction_id": txn_ref,
                "redirect_url": result.get("pp_RedirectURL"),
                "message": result.get("pp_ResponseMessage", ""),
                "gateway_response": result,
            }
        except requests.RequestException as e:
            return {
                "success": False,
                "transaction_id": txn_ref,
                "redirect_url": None,
                "message": str(e),
            }

    def verify_payment(self, transaction_id, **kwargs):
        # JazzCash sends callback; this is for manual verification
        return {
            "success": True,
            "status": "pending",
            "gateway_response": {},
        }

    def refund_payment(self, transaction_id, amount, **kwargs):
        return {
            "success": False,
            "message": "JazzCash refunds must be processed via merchant portal.",
        }

"""
Cash on Delivery gateway — no external API needed.
Payment is marked complete when the delivery person confirms cash received.
"""

import uuid

from .base import BasePaymentGateway


class CODGateway(BasePaymentGateway):
    """Cash on Delivery — simplest gateway."""

    def initiate_payment(self, order, amount, **kwargs):
        return {
            "success": True,
            "transaction_id": f"COD-{uuid.uuid4().hex[:8].upper()}",
            "redirect_url": None,
            "message": "Cash on Delivery — payment will be collected at delivery.",
        }

    def verify_payment(self, transaction_id, **kwargs):
        # COD is always "pending" until delivery person confirms
        return {
            "success": True,
            "status": "pending",
            "gateway_response": {"method": "cod"},
        }

    def refund_payment(self, transaction_id, amount, **kwargs):
        return {
            "success": True,
            "message": "COD refund processed manually.",
        }

"""
Manual JazzCash / EasyPaisa wallet transfer.

Customer sends money to the restaurant's published account number.
Staff confirms receipt in the ops dashboard — never auto-completed.
"""

import uuid

from .base import BasePaymentGateway


class ManualTransferGateway(BasePaymentGateway):
    """Pending-until-staff-confirm wallet transfer."""

    def __init__(self, payment_settings, method: str):
        self.payment_settings = payment_settings
        self.method = method
        self.details = payment_settings.transfer_details(method) or {}

    def initiate_payment(self, order, amount, **kwargs):
        reference = (kwargs.get("transfer_reference") or "").strip()
        transaction_id = reference or f"MAN-{uuid.uuid4().hex[:10].upper()}"
        label = self.details.get("label") or "Wallet"
        return {
            "success": True,
            "transaction_id": transaction_id,
            "redirect_url": None,
            "message": (
                f"Send Rs. {amount:.2f} via {label} to "
                f"{self.details.get('account_number', '')}. "
                "Restaurant will confirm when the transfer is received."
            ),
            "account_number": self.details.get("account_number", ""),
            "account_title": self.details.get("account_title", ""),
            "label": label,
            "transfer_reference": reference,
            "awaiting_staff_confirmation": True,
        }

    def verify_payment(self, transaction_id, **kwargs):
        return {
            "success": True,
            "status": "pending",
            "gateway_response": {
                "method": self.method,
                "awaiting_staff_confirmation": True,
            },
        }

    def refund_payment(self, transaction_id, amount, **kwargs):
        return {
            "success": True,
            "message": "Manual transfer refunds must be handled by the restaurant.",
        }

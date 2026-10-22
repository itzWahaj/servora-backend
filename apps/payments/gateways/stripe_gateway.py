"""
Stripe payment gateway integration.
Docs: https://stripe.com/docs/api
"""

import os

import stripe

from .base import BasePaymentGateway


class StripeGateway(BasePaymentGateway):
    """Stripe card payment gateway."""

    def __init__(self):
        stripe.api_key = os.getenv("STRIPE_SECRET_KEY", "")
        self.webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "")

    def initiate_payment(self, order, amount, **kwargs):
        try:
            # Create a PaymentIntent
            intent = stripe.PaymentIntent.create(
                amount=int(amount * 100),  # Amount in paisa/cents
                currency="pkr",
                metadata={
                    "order_id": str(order.id),
                    "order_number": order.order_number,
                },
                description=f"Order {order.order_number}",
            )
            return {
                "success": True,
                "transaction_id": intent.id,
                "client_secret": intent.client_secret,  # For frontend Stripe.js
                "redirect_url": None,
                "message": "Payment intent created.",
            }
        except stripe.error.StripeError as e:
            return {
                "success": False,
                "transaction_id": "",
                "redirect_url": None,
                "message": str(e),
            }

    def verify_payment(self, transaction_id, **kwargs):
        try:
            intent = stripe.PaymentIntent.retrieve(transaction_id)
            return {
                "success": intent.status == "succeeded",
                "status": intent.status,
                "gateway_response": {
                    "id": intent.id,
                    "status": intent.status,
                    "amount": intent.amount,
                },
            }
        except stripe.error.StripeError as e:
            return {
                "success": False,
                "status": "error",
                "gateway_response": {"error": str(e)},
            }

    def refund_payment(self, transaction_id, amount, **kwargs):
        try:
            refund = stripe.Refund.create(
                payment_intent=transaction_id,
                amount=int(amount * 100),
            )
            return {
                "success": refund.status == "succeeded",
                "message": f"Refund {refund.status}: {refund.id}",
            }
        except stripe.error.StripeError as e:
            return {
                "success": False,
                "message": str(e),
            }

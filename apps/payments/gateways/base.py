"""
Base payment gateway interface.
All gateways must implement these methods.
"""

from abc import ABC, abstractmethod
from typing import Any


class BasePaymentGateway(ABC):
    """Abstract base class for payment gateways."""

    @abstractmethod
    def initiate_payment(self, order, amount: float, **kwargs) -> dict:
        """
        Start a payment. Returns a dict with:
        - success: bool
        - transaction_id: str (if applicable)
        - redirect_url: str (if applicable, e.g. for JazzCash redirect flow)
        - message: str
        """
        pass

    @abstractmethod
    def verify_payment(self, transaction_id: str, **kwargs) -> dict:
        """
        Verify a payment's status. Returns a dict with:
        - success: bool
        - status: str
        - gateway_response: dict
        """
        pass

    @abstractmethod
    def refund_payment(self, transaction_id: str, amount: float, **kwargs) -> dict:
        """
        Refund a payment. Returns a dict with:
        - success: bool
        - message: str
        """
        pass

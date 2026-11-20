"""Celery tasks for the orders app."""

from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="orders.cancel_stale_orders")
def cancel_stale_orders_task(older_than_hours: int = 24) -> dict:
    """Periodic: cancel active orders older than one day."""
    from .services import cancel_stale_orders

    cancelled = cancel_stale_orders(older_than_hours=older_than_hours)
    return {
        "cancelled_count": len(cancelled),
        "order_numbers": [o.order_number for o in cancelled],
    }

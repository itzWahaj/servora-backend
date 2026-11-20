"""
Order domain helpers — stale auto-cancel, broadcasts.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.cache import cache
from django.utils import timezone

from .models import Order

logger = logging.getLogger(__name__)

ACTIVE_STATUSES = (
    Order.Status.PENDING,
    Order.Status.CONFIRMED,
    Order.Status.PREPARING,
    Order.Status.READY,
    Order.Status.OUT_FOR_DELIVERY,
)

# Active orders older than this are auto-cancelled.
STALE_ORDER_HOURS = 24
# Don't hammer the DB on every API list — at most once per minute.
STALE_SWEEP_CACHE_KEY = "orders:stale_auto_cancel_sweep"
STALE_SWEEP_INTERVAL_SEC = 60


def broadcast_order_event(order: Order, event_type: str = "order_status_update") -> None:
    """Push order payload to restaurant + customer WebSocket groups."""
    from .serializers import OrderSerializer

    channel_layer = get_channel_layer()
    if channel_layer is None:
        return

    order_data = OrderSerializer(order).data
    async_to_sync(channel_layer.group_send)(
        f"orders_restaurant_{order.restaurant_id}",
        {"type": "order.event", "event": event_type, "order": order_data},
    )
    async_to_sync(channel_layer.group_send)(
        f"orders_customer_{order.customer_id}",
        {"type": "order.event", "event": event_type, "order": order_data},
    )


def cancel_stale_orders(
    *,
    older_than_hours: int = STALE_ORDER_HOURS,
    broadcast: bool = True,
    notify: bool = True,
) -> list[Order]:
    """
    Cancel any still-active order whose placed_at is older than ``older_than_hours``.
    Returns the orders that were cancelled in this pass.
    """
    cutoff = timezone.now() - timedelta(hours=older_than_hours)
    qs = (
        Order.objects.filter(status__in=ACTIVE_STATUSES, placed_at__lt=cutoff)
        .select_related(
            "restaurant",
            "customer",
            "customer__customer_profile",
            "customer__staff_profile",
            "delivery_address",
            "payment",
            "rating",
        )
        .prefetch_related("items__modifiers")
        .order_by("placed_at")
    )

    cancelled: list[Order] = []
    for order in qs:
        try:
            order.update_status(Order.Status.CANCELLED)
            cancelled.append(order)
            if broadcast:
                broadcast_order_event(order, "order_status_update")
            if notify:
                try:
                    from apps.notifications.tasks import send_order_status_notification

                    send_order_status_notification.delay(
                        order.id, Order.Status.CANCELLED
                    )
                except Exception as exc:  # noqa: BLE001 — broker may be down
                    logger.warning(
                        "Could not queue cancel notification for %s: %s",
                        order.order_number,
                        exc,
                    )
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "Failed to auto-cancel order %s: %s", order.order_number, exc
            )

    if cancelled:
        logger.info(
            "Auto-cancelled %s stale order(s) older than %sh",
            len(cancelled),
            older_than_hours,
        )
    return cancelled


def maybe_cancel_stale_orders() -> list[Order]:
    """Throttled sweep safe to call from request paths."""
    if cache.get(STALE_SWEEP_CACHE_KEY):
        return []
    cache.set(STALE_SWEEP_CACHE_KEY, 1, STALE_SWEEP_INTERVAL_SEC)
    return cancel_stale_orders()

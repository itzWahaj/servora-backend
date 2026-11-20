"""
WebSocket consumers for real-time order updates.
1. OrderAdminConsumer — restaurant staff subscribe to their restaurant group
2. OrderCustomerConsumer — customer app subscribes to their personal order group
"""

import logging

from asgiref.sync import sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

logger = logging.getLogger(__name__)


@sync_to_async
def _staff_may_join(user, restaurant_id: str) -> bool:
    from apps.accounts.models import RestaurantMembership, User
    from apps.accounts.tenancy import KANBAN_ROLES

    if not user or not user.is_authenticated:
        return False
    if getattr(user, "role", None) == User.Role.PLATFORM_ADMIN:
        return False
    try:
        rid = int(restaurant_id)
    except (TypeError, ValueError):
        return False
    return RestaurantMembership.objects.filter(
        user=user,
        restaurant_id=rid,
        is_active=True,
        role__in=KANBAN_ROLES,
    ).exists()


class OrderAdminConsumer(AsyncJsonWebsocketConsumer):
    """
    WebSocket consumer for the staff ops console.
    Subscribes to: orders_restaurant_{restaurant_id}
    Requires active staff membership for that restaurant.
    """

    async def connect(self):
        self.user = self.scope.get("user")
        if not self.user or not self.user.is_authenticated:
            await self.close(code=4001)
            return

        self.restaurant_id = self.scope["url_route"]["kwargs"].get(
            "restaurant_id", ""
        )
        if not await _staff_may_join(self.user, self.restaurant_id):
            await self.close(code=4003)
            return

        self.group_name = f"orders_restaurant_{self.restaurant_id}"

        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

        logger.info(f"Staff {self.user.email} connected to {self.group_name}")

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
            logger.info(f"Staff disconnected from {self.group_name}")

    async def receive_json(self, content, **kwargs):
        msg_type = content.get("type")
        if msg_type == "ping":
            await self.send_json({"type": "pong"})

    async def order_event(self, event):
        await self.send_json({
            "type": event["event"],
            "order": event["order"],
        })


class OrderCustomerConsumer(AsyncJsonWebsocketConsumer):
    """
    WebSocket consumer for customer mobile app.
    Subscribes to: orders_customer_{user_id}
    """

    async def connect(self):
        self.user = self.scope.get("user")
        if not self.user or not self.user.is_authenticated:
            await self.close(code=4001)
            return

        self.group_name = f"orders_customer_{self.user.id}"

        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

        logger.info(f"Customer {self.user.email} connected to {self.group_name}")

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive_json(self, content, **kwargs):
        msg_type = content.get("type")
        if msg_type == "ping":
            await self.send_json({"type": "pong"})

    async def order_event(self, event):
        await self.send_json({
            "type": event["event"],
            "order": event["order"],
        })

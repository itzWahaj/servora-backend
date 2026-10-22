"""
WebSocket consumers for real-time order updates.
Two consumer types:
1. OrderAdminConsumer — admin panel subscribes to restaurant's order group
2. OrderCustomerConsumer — customer app subscribes to their personal order group
"""

import json
import logging

from channels.generic.websocket import AsyncJsonWebsocketConsumer

logger = logging.getLogger(__name__)


class OrderAdminConsumer(AsyncJsonWebsocketConsumer):
    """
    WebSocket consumer for the admin panel.
    Subscribes to: orders_restaurant_{restaurant_id}
    Receives: new orders, order status updates
    """

    async def connect(self):
        self.user = self.scope.get("user")
        if not self.user or not self.user.is_authenticated:
            await self.close(code=4001)
            return

        if self.user.role != "admin":
            await self.close(code=4003)
            return

        # Subscribe to the restaurant's order channel
        # For MVP, restaurant_id is passed as URL param
        self.restaurant_id = self.scope["url_route"]["kwargs"].get("restaurant_id", "1")
        self.group_name = f"orders_restaurant_{self.restaurant_id}"

        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

        logger.info(f"Admin {self.user.email} connected to {self.group_name}")

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
            logger.info(f"Admin disconnected from {self.group_name}")

    async def receive_json(self, content, **kwargs):
        """Handle messages from admin (e.g. acknowledgements)."""
        msg_type = content.get("type")
        if msg_type == "ping":
            await self.send_json({"type": "pong"})

    async def order_event(self, event):
        """Handler for order.event messages from the channel layer."""
        await self.send_json({
            "type": event["event"],
            "order": event["order"],
        })


class OrderCustomerConsumer(AsyncJsonWebsocketConsumer):
    """
    WebSocket consumer for customer mobile app.
    Subscribes to: orders_customer_{user_id}
    Receives: order status updates for their orders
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
        """Handle messages from customer (e.g. ping)."""
        msg_type = content.get("type")
        if msg_type == "ping":
            await self.send_json({"type": "pong"})

    async def order_event(self, event):
        """Handler for order.event messages from the channel layer."""
        await self.send_json({
            "type": event["event"],
            "order": event["order"],
        })

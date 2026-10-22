"""
WebSocket URL routing for Django Channels.
"""

from django.urls import re_path

from .consumers import OrderAdminConsumer, OrderCustomerConsumer

websocket_urlpatterns = [
    # Admin panel connects to: ws://host/ws/orders/admin/{restaurant_id}/
    re_path(
        r"ws/orders/admin/(?P<restaurant_id>\w+)/$",
        OrderAdminConsumer.as_asgi(),
    ),
    # Customer app connects to: ws://host/ws/orders/customer/
    re_path(
        r"ws/orders/customer/$",
        OrderCustomerConsumer.as_asgi(),
    ),
]

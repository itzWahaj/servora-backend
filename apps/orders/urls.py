from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import OrderViewSet
from .waiter_views import WaiterOrderViewSet

router = DefaultRouter()
router.register(r"waiter", WaiterOrderViewSet, basename="waiter-order")
router.register(r"", OrderViewSet, basename="order")

urlpatterns = [
    path("", include(router.urls)),
]

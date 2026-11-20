from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .platform_views import PlatformHealthView, PlatformRestaurantViewSet

router = DefaultRouter()
router.register(r"restaurants", PlatformRestaurantViewSet, basename="platform-restaurant")

urlpatterns = [
    path("health/", PlatformHealthView.as_view(), name="platform-health"),
    path("", include(router.urls)),
]

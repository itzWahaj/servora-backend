from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .platform_views import (
    PlatformAuditListView,
    PlatformHealthView,
    PlatformOverviewView,
    PlatformRestaurantViewSet,
)

router = DefaultRouter()
router.register(r"restaurants", PlatformRestaurantViewSet, basename="platform-restaurant")

urlpatterns = [
    path("health/", PlatformHealthView.as_view(), name="platform-health"),
    path("overview/", PlatformOverviewView.as_view(), name="platform-overview"),
    path("audit/", PlatformAuditListView.as_view(), name="platform-audit"),
    path("", include(router.urls)),
]

from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .platform_users import (
    PlatformMembershipDetailView,
    PlatformUserDetailView,
    PlatformUserListView,
)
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
    path("users/", PlatformUserListView.as_view(), name="platform-users"),
    path("users/<int:pk>/", PlatformUserDetailView.as_view(), name="platform-user-detail"),
    path(
        "memberships/<int:pk>/",
        PlatformMembershipDetailView.as_view(),
        name="platform-membership-detail",
    ),
    path("", include(router.urls)),
]

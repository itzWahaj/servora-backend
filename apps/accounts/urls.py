from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .device_views import DeviceRegisterView
from .guest_views import GuestCheckoutView
from .me_views import MeView
from .reward_views import LoyaltyRewardViewSet
from .views import AddressViewSet, CustomerProfileViewSet, FavoriteViewSet

router = DefaultRouter()
router.register(r"addresses", AddressViewSet, basename="address")
router.register(r"profile", CustomerProfileViewSet, basename="profile")
router.register(r"favorites", FavoriteViewSet, basename="favorite")
router.register(r"rewards", LoyaltyRewardViewSet, basename="loyalty-reward")

urlpatterns = [
    path("me/", MeView.as_view(), name="accounts-me"),
    path("guest-checkout/", GuestCheckoutView.as_view(), name="guest-checkout"),
    path("devices/", DeviceRegisterView.as_view(), name="accounts-devices"),
    path("", include(router.urls)),
]

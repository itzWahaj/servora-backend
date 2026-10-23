from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .guest_views import GuestCheckoutView
from .views import AddressViewSet, CustomerProfileViewSet, FavoriteViewSet

router = DefaultRouter()
router.register(r"addresses", AddressViewSet, basename="address")
router.register(r"profile", CustomerProfileViewSet, basename="profile")
router.register(r"favorites", FavoriteViewSet, basename="favorite")

urlpatterns = [
    path("guest-checkout/", GuestCheckoutView.as_view(), name="guest-checkout"),
    path("", include(router.urls)),
]

from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import AddressViewSet, CustomerProfileViewSet

router = DefaultRouter()
router.register(r"addresses", AddressViewSet, basename="address")
router.register(r"profile", CustomerProfileViewSet, basename="profile")

urlpatterns = [
    path("", include(router.urls)),
]

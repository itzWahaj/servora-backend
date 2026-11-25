from django.urls import path, include
from rest_framework.routers import DefaultRouter

from apps.accounts.reward_views import RestaurantLoyaltyRewardViewSet

from .membership_views import MembershipViewSet
from .table_views import RestaurantTableViewSet
from .views import RestaurantViewSet
from .voucher_admin_views import RestaurantVoucherViewSet

router = DefaultRouter()
router.register(r"memberships", MembershipViewSet, basename="restaurant-membership")
router.register(r"tables", RestaurantTableViewSet, basename="restaurant-table")
router.register(r"vouchers", RestaurantVoucherViewSet, basename="restaurant-voucher")
router.register(
    r"rewards", RestaurantLoyaltyRewardViewSet, basename="restaurant-reward"
)
router.register(r"", RestaurantViewSet, basename="restaurant")

urlpatterns = [
    path("", include(router.urls)),
]

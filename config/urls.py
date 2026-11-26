"""
URL configuration for the restaurant platform.
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from apps.accounts.auth_views import (
    ThrottledTokenObtainPairView,
    ThrottledTokenRefreshView,
)
from apps.accounts.device_views import DeviceRegisterView
from apps.accounts.google_auth import GoogleAuthView
from apps.accounts.password_reset import (
    PasswordResetCancelView,
    PasswordResetConfirmView,
    PasswordResetCopyPageView,
    PasswordResetRequestView,
    PasswordResetVerifyView,
)
from apps.accounts.phone_change import (
    PhoneChangeCancelView,
    PhoneChangeConfirmView,
    PhoneChangeRequestView,
)
from apps.restaurant.voucher_views import PublicVoucherListView, VoucherValidateView


urlpatterns = [
    path("admin/", admin.site.urls),

    # Auth — JWT create/refresh registered first with stricter throttles
    path("api/auth/jwt/create/", ThrottledTokenObtainPairView.as_view(), name="jwt-create"),
    path("api/auth/jwt/refresh/", ThrottledTokenRefreshView.as_view(), name="jwt-refresh"),
    path("api/auth/google/", GoogleAuthView.as_view(), name="auth-google"),
    path(
        "api/auth/password-reset/request/",
        PasswordResetRequestView.as_view(),
        name="password-reset-request",
    ),
    path(
        "api/auth/password-reset/cancel/",
        PasswordResetCancelView.as_view(),
        name="password-reset-cancel",
    ),
    path(
        "api/auth/password-reset/verify/",
        PasswordResetVerifyView.as_view(),
        name="password-reset-verify",
    ),
    path(
        "api/auth/password-reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="password-reset-confirm",
    ),
    path(
        "api/auth/password-reset/copy/",
        PasswordResetCopyPageView.as_view(),
        name="password-reset-copy",
    ),
    path(
        "api/auth/phone-change/request/",
        PhoneChangeRequestView.as_view(),
        name="phone-change-request",
    ),
    path(
        "api/auth/phone-change/cancel/",
        PhoneChangeCancelView.as_view(),
        name="phone-change-cancel",
    ),
    path(
        "api/auth/phone-change/confirm/",
        PhoneChangeConfirmView.as_view(),
        name="phone-change-confirm",
    ),
    path("api/auth/", include("djoser.urls")),
    path("api/auth/", include("djoser.urls.jwt")),

    # App endpoints
    path("api/accounts/", include("apps.accounts.urls")),
    path("api/platform/", include("apps.restaurant.platform_urls")),
    path("api/restaurant/", include("apps.restaurant.urls")),
    path("api/menu/", include("apps.menu.urls")),
    path(
        "api/vouchers/",
        PublicVoucherListView.as_view(),
        name="voucher-list-public",
    ),
    path(
        "api/vouchers/validate/",
        VoucherValidateView.as_view(),
        name="voucher-validate",
    ),
    # Prefer explicit path before the orders router so it is not treated as a pk
    path(
        "api/orders/validate-voucher/",
        VoucherValidateView.as_view(),
        name="order-validate-voucher",
    ),
    path("api/orders/", include("apps.orders.urls")),
    path("api/payments/", include("apps.payments.urls")),
    # Mobile client also probes these device aliases
    path(
        "api/devices/register/",
        DeviceRegisterView.as_view(),
        name="devices-register",
    ),
    path(
        "api/notifications/register/",
        DeviceRegisterView.as_view(),
        name="notifications-register",
    ),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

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
from apps.accounts.google_auth import GoogleAuthView


urlpatterns = [
    path("admin/", admin.site.urls),

    # Auth — JWT create/refresh registered first with stricter throttles
    path("api/auth/jwt/create/", ThrottledTokenObtainPairView.as_view(), name="jwt-create"),
    path("api/auth/jwt/refresh/", ThrottledTokenRefreshView.as_view(), name="jwt-refresh"),
    path("api/auth/google/", GoogleAuthView.as_view(), name="auth-google"),
    path("api/auth/", include("djoser.urls")),
    path("api/auth/", include("djoser.urls.jwt")),

    # App endpoints
    path("api/accounts/", include("apps.accounts.urls")),
    path("api/platform/", include("apps.restaurant.platform_urls")),
    path("api/restaurant/", include("apps.restaurant.urls")),
    path("api/menu/", include("apps.menu.urls")),
    path("api/orders/", include("apps.orders.urls")),
    path("api/payments/", include("apps.payments.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

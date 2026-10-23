"""Auth views with stricter production throttling."""

from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from config.throttling import AuthRateThrottle


class ThrottledTokenObtainPairView(TokenObtainPairView):
    """JWT login — limited to reduce brute-force attempts."""

    throttle_classes = [AuthRateThrottle]


class ThrottledTokenRefreshView(TokenRefreshView):
    """JWT refresh — same auth budget as login."""

    throttle_classes = [AuthRateThrottle]

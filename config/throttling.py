"""
Production-oriented DRF throttles.

Global anon/user limits protect the API without blocking a normal mobile
session (menu + ~8s store-status polls). Auth endpoints use a tighter scope
to slow credential stuffing.
"""

from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, UserRateThrottle


class AnonAPIThrottle(AnonRateThrottle):
    """Unauthenticated traffic — keyed by IP (shared across NAT)."""

    scope = "anon"


class UserAPIThrottle(UserRateThrottle):
    """Authenticated traffic — keyed by user id."""

    scope = "user"


class AuthRateThrottle(ScopedRateThrottle):
    """
    Login / token refresh / sensitive auth actions.
    Scope rate is configured as REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['auth'].
    """

    scope = "auth"

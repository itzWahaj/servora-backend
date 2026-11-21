"""Google Sign-In — verify ID token and issue app JWTs."""

from __future__ import annotations

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.restaurant.models import Restaurant
from config.throttling import AuthRateThrottle

from .models import CustomerProfile
from .tenancy import ensure_customer_membership

User = get_user_model()
logger = logging.getLogger(__name__)


def _google_client_ids() -> list[str]:
    raw = getattr(settings, "GOOGLE_CLIENT_IDS", "") or ""
    return [c.strip() for c in raw.split(",") if c.strip()]


def _resolve_restaurant(request) -> Restaurant | None:
    rid = request.data.get("restaurant_id") or request.headers.get(
        "X-Restaurant-Id"
    )
    try:
        return Restaurant.objects.get(pk=int(rid), is_active=True)
    except (TypeError, ValueError, Restaurant.DoesNotExist):
        return None


class GoogleAuthView(APIView):
    """
    Exchange a Google ID token for SimpleJWT access/refresh tokens.
    Creates a customer account on first sign-in.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes: list = []
    throttle_classes = [AuthRateThrottle]

    @transaction.atomic
    def post(self, request):
        token = (request.data.get("id_token") or "").strip()
        if not token:
            return Response(
                {"detail": "id_token is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        audiences = _google_client_ids()
        if not audiences:
            logger.error("GOOGLE_CLIENT_IDS is not configured")
            return Response(
                {"detail": "Google Sign-In is not configured on the server."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        info = None
        last_err: Exception | None = None
        for audience in audiences:
            try:
                info = google_id_token.verify_oauth2_token(
                    token,
                    google_requests.Request(),
                    audience,
                )
                break
            except ValueError as exc:
                last_err = exc
        if info is None:
            logger.info("Google token verify failed: %s", last_err)
            return Response(
                {"detail": "Invalid Google sign-in token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if info.get("email_verified") is False:
            return Response(
                {"detail": "Google email is not verified."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = (info.get("email") or "").strip().lower()
        if not email:
            return Response(
                {"detail": "Google account has no email."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        full_name = (info.get("name") or "").strip() or email.split("@")[0]
        picture = (info.get("picture") or "").strip()

        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            user = User(email=email, role=User.Role.CUSTOMER, is_active=True)
            user.set_unusable_password()
            user.save()
        else:
            if user.role == User.Role.PLATFORM_ADMIN:
                return Response(
                    {"detail": "This account cannot sign in via Google here."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if user.role != User.Role.CUSTOMER:
                # Staff/admin emails should not become guest customers via mobile
                if user.role in (User.Role.ADMIN, User.Role.STAFF):
                    return Response(
                        {
                            "detail": "Use the staff portal for this account."
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        profile, profile_created = CustomerProfile.objects.get_or_create(
            user=user,
            defaults={"full_name": full_name, "avatar_url": picture or ""},
        )
        if not profile_created:
            updates: list[str] = []
            if not profile.full_name and full_name:
                profile.full_name = full_name
                updates.append("full_name")
            if picture and profile.avatar_url != picture:
                profile.avatar_url = picture
                updates.append("avatar_url")
            if updates:
                profile.save(update_fields=updates)

        restaurant = _resolve_restaurant(request)
        if restaurant is not None:
            ensure_customer_membership(user, restaurant)

        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
            },
            status=status.HTTP_200_OK,
        )

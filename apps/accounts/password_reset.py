"""
Email OTP password reset for the mobile app.

Flow:
  1. POST /api/auth/password-reset/request/  { email }
  2. Customer receives a 6-digit code by email
  3. POST /api/auth/password-reset/confirm/  { email, otp, new_password }
"""

from __future__ import annotations

import hashlib
import logging
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from config.throttling import AuthRateThrottle

User = get_user_model()
logger = logging.getLogger(__name__)

OTP_TTL_SECONDS = 10 * 60
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN = 45


def _cache_key(email: str) -> str:
    return f"pwd_reset_otp:{email.strip().lower()}"


def _cooldown_key(email: str) -> str:
    return f"pwd_reset_otp_cd:{email.strip().lower()}"


def _hash_otp(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(min_length=4, max_length=8)
    new_password = serializers.CharField(min_length=8, max_length=128)

    def validate_otp(self, value: str) -> str:
        digits = "".join(ch for ch in value if ch.isdigit())
        if len(digits) != 6:
            raise serializers.ValidationError("Enter the 6-digit code from your email.")
        return digits


class PasswordResetRequestView(APIView):
    """Send a one-time password to the account email (if it exists)."""

    authentication_classes = []
    permission_classes = []
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        ser = PasswordResetRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        email = ser.validated_data["email"].strip().lower()

        # Always the same response — do not reveal whether the email exists.
        ok_body = {
            "detail": (
                "If that email is registered, a 6-digit code is on its way. "
                "Check your inbox and spam folder."
            )
        }

        if cache.get(_cooldown_key(email)):
            return Response(
                {
                    "detail": "Please wait a moment before requesting another code.",
                    "email": "Please wait a moment before requesting another code.",
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        user = User.objects.filter(email__iexact=email).first()
        if not user or not user.is_active:
            return Response(ok_body, status=status.HTTP_200_OK)

        code = f"{secrets.randbelow(1_000_000):06d}"
        cache.set(
            _cache_key(email),
            {"hash": _hash_otp(code), "attempts": 0},
            OTP_TTL_SECONDS,
        )
        cache.set(_cooldown_key(email), True, OTP_RESEND_COOLDOWN)

        brand = getattr(settings, "EMAIL_SUBJECT_PREFIX", "") or ""
        subject = f"{brand}Your password reset code".strip()
        message = (
            f"Your password reset code is: {code}\n\n"
            f"It expires in 10 minutes.\n"
            f"If you did not request this, you can ignore this email.\n"
        )
        try:
            send_mail(
                subject=subject,
                message=message,
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
                recipient_list=[user.email],
                fail_silently=False,
            )
        except Exception:
            logger.exception("Failed to send password reset OTP to %s", email)
            cache.delete(_cache_key(email))
            cache.delete(_cooldown_key(email))
            return Response(
                {
                    "detail": (
                        "Could not send the reset email right now. "
                        "Try again shortly or contact the restaurant."
                    )
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(ok_body, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    """Verify OTP and set a new password."""

    authentication_classes = []
    permission_classes = []
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        ser = PasswordResetConfirmSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        email = ser.validated_data["email"].strip().lower()
        otp = ser.validated_data["otp"]
        new_password = ser.validated_data["new_password"]

        payload = cache.get(_cache_key(email))
        if not payload or not isinstance(payload, dict):
            return Response(
                {
                    "otp": "Code expired or not found. Request a new one.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        attempts = int(payload.get("attempts") or 0)
        if attempts >= OTP_MAX_ATTEMPTS:
            cache.delete(_cache_key(email))
            return Response(
                {
                    "otp": "Too many incorrect attempts. Request a new code.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if _hash_otp(otp) != payload.get("hash"):
            payload["attempts"] = attempts + 1
            cache.set(_cache_key(email), payload, OTP_TTL_SECONDS)
            remaining = OTP_MAX_ATTEMPTS - payload["attempts"]
            return Response(
                {
                    "otp": (
                        f"Incorrect code. {remaining} attempt"
                        f"{'s' if remaining != 1 else ''} left."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(email__iexact=email).first()
        if not user or not user.is_active:
            cache.delete(_cache_key(email))
            return Response(
                {"email": "No active account found for this email."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            return Response(
                {"new_password": list(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.set_password(new_password)
        user.save(update_fields=["password", "updated_at"])
        cache.delete(_cache_key(email))
        cache.delete(_cooldown_key(email))

        return Response(
            {"detail": "Password updated. You can sign in with your new password."},
            status=status.HTTP_200_OK,
        )

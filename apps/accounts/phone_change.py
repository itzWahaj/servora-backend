"""
Email OTP phone add/change for the signed-in mobile customer.

Flow (mirrors password-reset):
  1. POST /api/auth/phone-change/request/  { phone }   (auth required)
  2. Customer receives a 6-digit code by email
  3. POST /api/auth/phone-change/confirm/  { phone, otp }
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from html import escape
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.password_reset import (
    OTP_MAX_ATTEMPTS,
    OTP_RESEND_COOLDOWN,
    OTP_TTL_SECONDS,
    _absolute_media_url,
    _brand_name,
    _hash_otp,
    _normalize_otp,
    _public_origin,
    _resolve_restaurant,
    _smtp_from_address,
    _support_line,
)
from config.throttling import AuthRateThrottle

User = get_user_model()
logger = logging.getLogger(__name__)


def _cache_key(user_id: int) -> str:
    return f"phone_change_otp:{user_id}"


def _cooldown_key(user_id: int) -> str:
    return f"phone_change_otp_cd:{user_id}"


def _normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) >= 12 and digits.startswith("92"):
        digits = "0" + digits[2:]
    if len(digits) == 10 and digits.startswith("3"):
        digits = "0" + digits
    return digits[:11]


def _is_valid_pk_mobile(phone: str) -> bool:
    return bool(re.fullmatch(r"03\d{9}", phone or ""))


def _build_phone_change_email(
    *,
    brand: str,
    code: str,
    phone: str,
    support: str,
    logo_url: str = "",
    copy_url: str = "",
) -> tuple[str, str, str]:
    safe_brand = escape(brand)
    safe_code = escape(code)
    safe_phone = escape(phone)
    safe_support = escape(support)
    safe_logo = escape(logo_url) if logo_url else ""
    safe_copy = escape(copy_url) if copy_url else ""

    subject = f"Verify phone number — {brand}"

    text = (
        f"{brand}\n"
        f"{'—' * max(12, len(brand))}\n\n"
        f"Hi,\n\n"
        f"We received a request to update the mobile number on your {brand} account "
        f"to {phone}.\n\n"
        f"Your verification code:\n\n"
        f"    {code}\n\n"
        f"This code expires in 10 minutes.\n"
    )
    if copy_url:
        text += f"\nCopy your code: {copy_url}\n"
    text += (
        f"\nIf you did not request this change, you can safely ignore this email. "
        f"Your phone number will stay the same.\n\n"
        f"{support}\n\n"
        f"— The {brand} team\n"
    )

    logo_block = ""
    if safe_logo:
        logo_block = f"""
              <table role="presentation" cellspacing="0" cellpadding="0" style="margin:0 0 18px;">
                <tr>
                  <td style="background:#FFFCF7;border:1px solid #E9DED5;border-radius:16px;padding:10px;">
                    <img src="{safe_logo}" width="56" height="56" alt="{safe_brand}"
                      style="display:block;width:56px;height:56px;border-radius:12px;object-fit:cover;border:0;" />
                  </td>
                </tr>
              </table>
"""

    copy_button = ""
    if safe_copy:
        copy_button = f"""
              <table role="presentation" cellspacing="0" cellpadding="0" style="margin:0 auto 8px;">
                <tr>
                  <td align="center" style="border-radius:12px;background:#3A2018;">
                    <a href="{safe_copy}"
                      style="display:inline-block;padding:12px 22px;font-size:14px;font-weight:700;color:#FFF8EC;text-decoration:none;font-family:Arial,Helvetica,sans-serif;border-radius:12px;">
                      Copy code
                    </a>
                  </td>
                </tr>
              </table>
"""

    html = f"""\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_brand} phone verification</title>
</head>
<body style="margin:0;padding:0;background:#F3EEE8;font-family:Arial,Helvetica,sans-serif;-webkit-font-smoothing:antialiased;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#F3EEE8;padding:32px 14px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background:#FFFFFF;border:1px solid #E6DCD2;border-radius:22px;overflow:hidden;">
          <tr>
            <td style="padding:28px 28px 8px;">
{logo_block}
              <p style="margin:0 0 6px;font-size:11px;letter-spacing:0.16em;text-transform:uppercase;color:#B08A2E;font-weight:700;">
                Security verification
              </p>
              <h1 style="margin:0 0 10px;font-size:24px;line-height:1.25;color:#2B1A15;font-weight:800;">
                Confirm your new number
              </h1>
              <p style="margin:0 0 22px;font-size:15px;line-height:1.6;color:#6E5C52;">
                Enter this code in the app to set your mobile number to
                <strong style="color:#2B1A15;">{safe_phone}</strong>. It expires in
                <strong style="color:#2B1A15;">10 minutes</strong>.
              </p>
            </td>
          </tr>
          <tr>
            <td style="padding:0 28px 8px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td align="center" style="background:#FFFCF7;border:1px solid #E6DCD2;border-radius:16px;padding:22px 16px;">
                    <p style="margin:0 0 8px;font-size:11px;letter-spacing:0.14em;text-transform:uppercase;color:#8A776B;font-weight:700;">
                      Your verification code
                    </p>
                    <p style="margin:0;font-size:36px;letter-spacing:0.34em;font-weight:800;color:#3A2018;">
                      {safe_code}
                    </p>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding:18px 28px 8px;" align="center">
{copy_button}
            </td>
          </tr>
          <tr>
            <td style="padding:8px 28px 24px;">
              <p style="margin:0;font-size:13px;line-height:1.55;color:#6E5C52;">
                If you didn’t request this, you can ignore this email. Your number won’t change.
              </p>
              <p style="margin:18px 0 0;font-size:12px;line-height:1.55;color:#9A8B80;">
                {safe_support}
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""
    return subject, text, html


def _send_phone_change_email(
    *,
    to_email: str,
    brand: str,
    code: str,
    phone: str,
    support: str,
    logo_url: str = "",
    copy_url: str = "",
) -> None:
    subject, text, html = _build_phone_change_email(
        brand=brand,
        code=code,
        phone=phone,
        support=support,
        logo_url=logo_url,
        copy_url=copy_url,
    )
    from_addr = _smtp_from_address()
    msg = EmailMultiAlternatives(
        subject=subject,
        body=text,
        from_email=f"{brand} <{from_addr}>",
        to=[to_email],
    )
    msg.attach_alternative(html, "text/html")
    msg.send(fail_silently=False)


class PhoneChangeRequestSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20)

    def validate_phone(self, value: str) -> str:
        phone = _normalize_phone(value)
        if not _is_valid_pk_mobile(phone):
            raise serializers.ValidationError(
                "Enter a valid mobile number (03#########)."
            )
        return phone


class PhoneChangeConfirmSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20)
    otp = serializers.CharField(min_length=4, max_length=8)

    def validate_phone(self, value: str) -> str:
        phone = _normalize_phone(value)
        if not _is_valid_pk_mobile(phone):
            raise serializers.ValidationError(
                "Enter a valid mobile number (03#########)."
            )
        return phone

    def validate_otp(self, value: str) -> str:
        return _normalize_otp(value)


def _check_otp(user_id: int, otp: str) -> tuple[dict | None, Response | None]:
    payload = cache.get(_cache_key(user_id))
    if not payload or not isinstance(payload, dict):
        return None, Response(
            {"otp": "Code expired or not found. Request a new one."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    attempts = int(payload.get("attempts") or 0)
    if attempts >= OTP_MAX_ATTEMPTS:
        cache.delete(_cache_key(user_id))
        return None, Response(
            {"otp": "Too many incorrect attempts. Request a new code."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if _hash_otp(otp) != payload.get("hash"):
        payload["attempts"] = attempts + 1
        cache.set(_cache_key(user_id), payload, OTP_TTL_SECONDS)
        remaining = OTP_MAX_ATTEMPTS - payload["attempts"]
        return None, Response(
            {
                "otp": (
                    f"Incorrect code. {remaining} attempt"
                    f"{'s' if remaining != 1 else ''} left."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    return payload, None


class PhoneChangeRequestView(APIView):
    """Send a verification code to the signed-in user's email."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        ser = PhoneChangeRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        phone = ser.validated_data["phone"]
        user = request.user

        if not user.is_active:
            return Response(
                {"detail": "Account is inactive."},
                status=status.HTTP_403_FORBIDDEN,
            )

        email = (getattr(user, "email", "") or "").strip().lower()
        if not email or email.endswith("@guest.local") or "@guest." in email:
            return Response(
                {
                    "detail": (
                        "This account has no email on file for verification. "
                        "Please contact the restaurant for help."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        current = _normalize_phone(getattr(user, "phone", "") or "")
        if current and current == phone:
            return Response(
                {"phone": "This is already your saved number."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        taken = (
            User.objects.filter(phone=phone)
            .exclude(pk=user.pk)
            .exists()
        )
        if taken:
            return Response(
                {
                    "phone": (
                        "This phone number is already registered with another account."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if cache.get(_cooldown_key(user.id)):
            return Response(
                {
                    "detail": "Please wait a moment before requesting another code.",
                    "phone": "Please wait a moment before requesting another code.",
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        restaurant = _resolve_restaurant(request)
        brand = _brand_name(restaurant)
        logo_url = _absolute_media_url(
            getattr(restaurant, "logo_url", "") if restaurant else "",
            request,
        )

        code = f"{secrets.randbelow(1_000_000):06d}"
        cache.set(
            _cache_key(user.id),
            {"hash": _hash_otp(code), "attempts": 0, "phone": phone},
            OTP_TTL_SECONDS,
        )
        cache.set(_cooldown_key(user.id), True, OTP_RESEND_COOLDOWN)

        origin = _public_origin(request)
        copy_url = ""
        if origin:
            qs = urlencode({"code": code, "brand": brand})
            # Reuse the password-reset copy page — same UX for pasting the code.
            copy_url = f"{origin}/api/auth/password-reset/copy/?{qs}"

        try:
            _send_phone_change_email(
                to_email=user.email,
                brand=brand,
                code=code,
                phone=phone,
                support=_support_line(restaurant),
                logo_url=logo_url,
                copy_url=copy_url,
            )
        except Exception:
            logger.exception(
                "Failed to send phone-change OTP to user=%s email=%s",
                user.id,
                email,
            )
            cache.delete(_cache_key(user.id))
            cache.delete(_cooldown_key(user.id))
            return Response(
                {
                    "detail": (
                        "Could not send the verification email right now. "
                        "Try again shortly."
                    )
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        masked = email
        if "@" in email:
            local, _, domain = email.partition("@")
            keep = min(2, len(local))
            masked = f"{local[:keep]}{'•' * max(1, len(local) - keep)}@{domain}"

        return Response(
            {
                "detail": f"A 6-digit code was sent to {masked}.",
                "email_hint": masked,
                "expires_in": OTP_TTL_SECONDS,
                "resend_in": OTP_RESEND_COOLDOWN,
            },
            status=status.HTTP_200_OK,
        )


class PhoneChangeCancelView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        cache.delete(_cache_key(request.user.id))
        return Response(
            {"detail": "Phone verification cancelled."},
            status=status.HTTP_200_OK,
        )


class PhoneChangeConfirmView(APIView):
    """Verify OTP and save the new phone number."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        ser = PhoneChangeConfirmSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        phone = ser.validated_data["phone"]
        otp = ser.validated_data["otp"]
        user = request.user

        payload, err = _check_otp(user.id, otp)
        if err is not None:
            return err

        assert payload is not None
        pending = _normalize_phone(str(payload.get("phone") or ""))
        if pending != phone:
            return Response(
                {
                    "phone": (
                        "This number doesn’t match the one we sent the code for. "
                        "Start again with the correct number."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        taken = (
            User.objects.filter(phone=phone)
            .exclude(pk=user.pk)
            .exists()
        )
        if taken:
            cache.delete(_cache_key(user.id))
            return Response(
                {
                    "phone": (
                        "This phone number is already registered with another account."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.phone = phone
        user.save(update_fields=["phone", "updated_at"])
        cache.delete(_cache_key(user.id))
        cache.delete(_cooldown_key(user.id))

        return Response(
            {
                "detail": "Phone number updated.",
                "phone": phone,
            },
            status=status.HTTP_200_OK,
        )

"""
Email OTP password reset for the mobile app.

Flow:
  1. POST /api/auth/password-reset/request/  { email }
  2. Customer receives a branded 6-digit code by email
  3. POST /api/auth/password-reset/confirm/  { email, otp, new_password }

Also:
  GET /api/auth/password-reset/copy/?code=######&brand=Name
  → lightweight page with one-tap Copy (email clients can't use clipboard JS).
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from html import escape
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import EmailMultiAlternatives
from django.http import HttpResponse
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from config.throttling import AuthRateThrottle

User = get_user_model()
logger = logging.getLogger(__name__)

OTP_TTL_SECONDS = 10 * 60
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN = 60


def _cache_key(email: str) -> str:
    return f"pwd_reset_otp:{email.strip().lower()}"


def _cooldown_key(email: str) -> str:
    return f"pwd_reset_otp_cd:{email.strip().lower()}"


def _hash_otp(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def _smtp_from_address() -> str:
    raw = (getattr(settings, "DEFAULT_FROM_EMAIL", None) or "").strip()
    if not raw:
        return getattr(settings, "EMAIL_HOST_USER", "") or "noreply@example.com"
    match = re.search(r"<([^>]+)>", raw)
    if match:
        return match.group(1).strip()
    return raw


def _public_origin(request=None) -> str:
    configured = (getattr(settings, "PUBLIC_BASE_URL", None) or "").strip().rstrip("/")
    if configured:
        return configured
    if request is not None:
        return request.build_absolute_uri("/").rstrip("/")
    return ""


def _absolute_media_url(url: str, request=None) -> str:
    value = (url or "").strip()
    if not value:
        return ""
    if value.startswith("http://") or value.startswith("https://"):
        return value
    origin = _public_origin(request)
    if not origin:
        return value
    if value.startswith("/"):
        return f"{origin}{value}"
    return f"{origin}/{value}"


def _resolve_restaurant(request):
    """Best-effort tenant from X-Restaurant-Id (mobile always sends it)."""
    from apps.restaurant.models import Restaurant

    raw = (
        request.headers.get("X-Restaurant-Id")
        or request.META.get("HTTP_X_RESTAURANT_ID")
        or request.query_params.get("restaurant_id")
        or ""
    )
    try:
        rid = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if rid <= 0:
        return None
    return (
        Restaurant.objects.filter(pk=rid, is_active=True)
        .only("id", "name", "email", "phone", "slug", "logo_url")
        .first()
    )


def _brand_name(restaurant) -> str:
    if restaurant and restaurant.name:
        return restaurant.name.strip()
    return "Servora"


def _support_line(restaurant) -> str:
    parts = []
    if restaurant:
        if restaurant.phone:
            parts.append(f"Phone: {restaurant.phone}")
        if restaurant.email:
            parts.append(f"Email: {restaurant.email}")
    if not parts:
        return "If you need help, reply to this email or contact the restaurant."
    return "Need help? " + " · ".join(parts)


def _build_reset_email(
    *,
    brand: str,
    code: str,
    support: str,
    logo_url: str = "",
    copy_url: str = "",
) -> tuple[str, str, str]:
    """Return subject, plain text, HTML."""
    safe_brand = escape(brand)
    safe_code = escape(code)
    safe_support = escape(support)
    safe_logo = escape(logo_url) if logo_url else ""
    safe_copy = escape(copy_url) if copy_url else ""

    subject = f"Password reset code — {brand}"

    text = (
        f"{brand}\n"
        f"{'—' * max(12, len(brand))}\n\n"
        f"Hi,\n\n"
        f"We received a request to reset the password for your {brand} account.\n\n"
        f"Your verification code:\n\n"
        f"    {code}\n\n"
        f"This code expires in 10 minutes.\n"
    )
    if copy_url:
        text += f"\nCopy your code: {copy_url}\n"
    text += (
        f"\nIf you did not request a password reset, you can safely ignore this email. "
        f"Your password will stay the same.\n\n"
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
              <p style="margin:0 0 18px;font-size:12px;line-height:1.45;color:#9A8B80;text-align:center;font-family:Arial,Helvetica,sans-serif;">
                Opens a secure page where you can copy the code in one tap.
              </p>
"""

    html = f"""\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_brand} password reset</title>
</head>
<body style="margin:0;padding:0;background:#F3EEE8;font-family:Arial,Helvetica,sans-serif;-webkit-font-smoothing:antialiased;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#F3EEE8;padding:32px 14px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background:#FFFFFF;border:1px solid #E6DCD2;border-radius:22px;overflow:hidden;box-shadow:0 10px 30px rgba(58,32,24,0.06);">
          <tr>
            <td style="padding:28px 28px 8px;">
{logo_block}
              <p style="margin:0 0 6px;font-size:11px;letter-spacing:0.16em;text-transform:uppercase;color:#B08A2E;font-weight:700;">
                Security verification
              </p>
              <h1 style="margin:0 0 10px;font-size:24px;line-height:1.25;color:#2B1A15;font-weight:800;">
                Reset your {safe_brand} password
              </h1>
              <p style="margin:0 0 22px;font-size:15px;line-height:1.6;color:#6E5C52;">
                Use the code below in the app to choose a new password. For your security, it expires in <strong style="color:#2B1A15;">10 minutes</strong>.
              </p>
            </td>
          </tr>
          <tr>
            <td style="padding:0 28px 8px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td align="center" style="background:linear-gradient(180deg,#FFFCF7 0%,#F8F1E8 100%);border:1px solid #E6DCD2;border-radius:16px;padding:22px 16px;">
                    <p style="margin:0 0 8px;font-size:11px;letter-spacing:0.14em;text-transform:uppercase;color:#8A776B;font-weight:700;">
                      Your verification code
                    </p>
                    <p style="margin:0;font-size:36px;letter-spacing:0.34em;font-weight:800;color:#3A2018;-webkit-user-select:all;user-select:all;font-variant-numeric:tabular-nums;">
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
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#FAF7F3;border-radius:14px;">
                <tr>
                  <td style="padding:14px 16px;">
                    <p style="margin:0 0 6px;font-size:13px;line-height:1.5;color:#2B1A15;font-weight:700;">
                      Didn’t request this?
                    </p>
                    <p style="margin:0;font-size:13px;line-height:1.55;color:#6E5C52;">
                      You can ignore this email. Your password will not change unless someone enters this code in the app.
                    </p>
                  </td>
                </tr>
              </table>
              <p style="margin:18px 0 0;font-size:12px;line-height:1.55;color:#9A8B80;">
                {safe_support}
              </p>
            </td>
          </tr>
          <tr>
            <td style="padding:16px 28px 24px;border-top:1px solid #EFE7DF;">
              <p style="margin:0;font-size:12px;color:#9A8B80;">
                Sent by <strong style="color:#6E5C52;">{safe_brand}</strong>
              </p>
            </td>
          </tr>
        </table>
        <p style="margin:16px 0 0;font-size:11px;color:#A8988C;max-width:560px;">
          This message was sent because a password reset was requested for an account using this email address.
        </p>
      </td>
    </tr>
  </table>
</body>
</html>
"""
    return subject, text, html


def _send_reset_otp_email(
    *,
    to_email: str,
    brand: str,
    code: str,
    support: str,
    logo_url: str = "",
    copy_url: str = "",
) -> None:
    subject, text, html = _build_reset_email(
        brand=brand,
        code=code,
        support=support,
        logo_url=logo_url,
        copy_url=copy_url,
    )
    from_addr = _smtp_from_address()
    from_email = f"{brand} <{from_addr}>"

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text,
        from_email=from_email,
        to=[to_email],
    )
    msg.attach_alternative(html, "text/html")
    msg.send(fail_silently=False)


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetCancelSerializer(serializers.Serializer):
    email = serializers.EmailField()


def _normalize_otp(value: str) -> str:
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) != 6:
        raise serializers.ValidationError("Enter the 6-digit code from your email.")
    return digits


class PasswordResetVerifySerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(min_length=4, max_length=8)

    def validate_otp(self, value: str) -> str:
        return _normalize_otp(value)


class PasswordResetConfirmSerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(min_length=4, max_length=8)
    new_password = serializers.CharField(min_length=8, max_length=128)

    def validate_otp(self, value: str) -> str:
        return _normalize_otp(value)


def _consume_otp_check(email: str, otp: str) -> tuple[dict | None, Response | None]:
    """
    Validate OTP against cache. On success returns (payload, None).
    On failure returns (None, error Response). Does not delete the OTP.
    """
    payload = cache.get(_cache_key(email))
    if not payload or not isinstance(payload, dict):
        return None, Response(
            {"otp": "Code expired or not found. Request a new one."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    attempts = int(payload.get("attempts") or 0)
    if attempts >= OTP_MAX_ATTEMPTS:
        cache.delete(_cache_key(email))
        return None, Response(
            {"otp": "Too many incorrect attempts. Request a new code."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if _hash_otp(otp) != payload.get("hash"):
        payload["attempts"] = attempts + 1
        cache.set(_cache_key(email), payload, OTP_TTL_SECONDS)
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


class PasswordResetCopyPageView(APIView):
    """
    Lightweight page opened from the email "Copy code" button.
    Email clients cannot run clipboard JS, so this page does the copy.
    """

    authentication_classes = []
    permission_classes = []

    def get(self, request):
        raw = (request.query_params.get("code") or "").strip()
        code = "".join(ch for ch in raw if ch.isdigit())[:6]
        brand = (request.query_params.get("brand") or "Your restaurant").strip()[:80]
        safe_brand = escape(brand)
        safe_code = escape(code) if len(code) == 6 else ""

        if len(code) != 6:
            body = f"""<!DOCTYPE html><html><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/><title>Invalid code</title></head>
<body style="margin:0;font-family:Arial,sans-serif;background:#F3EEE8;display:flex;min-height:100vh;align-items:center;justify-content:center;">
  <div style="background:#fff;border:1px solid #E6DCD2;border-radius:18px;padding:28px;max-width:360px;text-align:center;">
    <h1 style="margin:0 0 8px;font-size:18px;color:#2B1A15;">Link expired or invalid</h1>
    <p style="margin:0;font-size:14px;color:#6E5C52;">Open the latest password reset email and tap Copy code again.</p>
  </div>
</body></html>"""
            return HttpResponse(body, content_type="text/html; charset=utf-8")

        # Auto-copy on load + manual button fallback.
        body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Copy code — {safe_brand}</title>
  <style>
    :root {{ color-scheme: light; }}
    body {{
      margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
      padding: 24px 16px; background: #F3EEE8; font-family: Arial, Helvetica, sans-serif;
    }}
    .card {{
      width: 100%; max-width: 380px; background: #fff; border: 1px solid #E6DCD2;
      border-radius: 22px; padding: 28px 22px; text-align: center;
      box-shadow: 0 12px 32px rgba(58,32,24,0.08);
    }}
    .eyebrow {{ margin: 0 0 8px; font-size: 11px; letter-spacing: 0.14em; text-transform: uppercase; color: #B08A2E; font-weight: 700; }}
    h1 {{ margin: 0 0 8px; font-size: 20px; color: #2B1A15; }}
    p {{ margin: 0 0 18px; font-size: 14px; line-height: 1.5; color: #6E5C52; }}
    .code {{
      margin: 0 0 18px; padding: 16px; border-radius: 14px; background: #FFFCF7;
      border: 1px solid #E6DCD2; font-size: 34px; letter-spacing: 0.28em; font-weight: 800;
      color: #3A2018; user-select: all; -webkit-user-select: all;
    }}
    button {{
      width: 100%; border: 0; border-radius: 12px; padding: 14px 16px; background: #3A2018;
      color: #FFF8EC; font-size: 15px; font-weight: 700; cursor: pointer;
    }}
    .status {{ margin: 14px 0 0; min-height: 20px; font-size: 13px; color: #4D8A35; font-weight: 600; }}
    .hint {{ margin: 10px 0 0; font-size: 12px; color: #9A8B80; }}
  </style>
</head>
<body>
  <div class="card">
    <p class="eyebrow">{safe_brand}</p>
    <h1>Copy your reset code</h1>
    <p>Paste this 6-digit code in the app to continue.</p>
    <div class="code" id="code">{safe_code}</div>
    <button type="button" id="copyBtn">Copy code</button>
    <div class="status" id="status" aria-live="polite"></div>
    <p class="hint">You can close this page after copying.</p>
  </div>
  <script>
    (function () {{
      var code = {repr(code)};
      var statusEl = document.getElementById("status");
      var btn = document.getElementById("copyBtn");
      function setStatus(msg, ok) {{
        statusEl.textContent = msg;
        statusEl.style.color = ok ? "#4D8A35" : "#D9362B";
      }}
      async function copy() {{
        try {{
          if (navigator.clipboard && navigator.clipboard.writeText) {{
            await navigator.clipboard.writeText(code);
          }} else {{
            var range = document.createRange();
            range.selectNodeContents(document.getElementById("code"));
            var sel = window.getSelection();
            sel.removeAllRanges();
            sel.addRange(range);
            document.execCommand("copy");
            sel.removeAllRanges();
          }}
          setStatus("Copied to clipboard", true);
          btn.textContent = "Copied";
        }} catch (e) {{
          setStatus("Long-press the code to copy", false);
        }}
      }}
      btn.addEventListener("click", copy);
      copy();
    }})();
  </script>
</body>
</html>"""
        return HttpResponse(body, content_type="text/html; charset=utf-8")


class PasswordResetCancelView(APIView):
    """
    Invalidate an outstanding OTP when the customer leaves the reset flow
    (back to sign-in, closes the app, etc.).
    """

    authentication_classes = []
    permission_classes = []
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        ser = PasswordResetCancelSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        email = ser.validated_data["email"].strip().lower()
        cache.delete(_cache_key(email))
        # Keep resend cooldown so spammy leave/return loops stay limited.
        return Response(
            {"detail": "Password reset code cancelled."},
            status=status.HTTP_200_OK,
        )


class PasswordResetRequestView(APIView):
    """Send a one-time password to the account email (if it exists)."""

    authentication_classes = []
    permission_classes = []
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        ser = PasswordResetRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        email = ser.validated_data["email"].strip().lower()
        restaurant = _resolve_restaurant(request)
        brand = _brand_name(restaurant)
        logo_url = _absolute_media_url(
            getattr(restaurant, "logo_url", "") if restaurant else "",
            request,
        )

        ok_body = {
            "detail": (
                "If that email is registered, a 6-digit code is on its way. "
                "Check your inbox and spam folder."
            ),
            "expires_in": OTP_TTL_SECONDS,
            "resend_in": OTP_RESEND_COOLDOWN,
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

        origin = _public_origin(request)
        copy_url = ""
        if origin:
            qs = urlencode({"code": code, "brand": brand})
            copy_url = f"{origin}/api/auth/password-reset/copy/?{qs}"

        try:
            _send_reset_otp_email(
                to_email=user.email,
                brand=brand,
                code=code,
                support=_support_line(restaurant),
                logo_url=logo_url,
                copy_url=copy_url,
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


class PasswordResetVerifyView(APIView):
    """Validate the email OTP before showing the new-password form."""

    authentication_classes = []
    permission_classes = []
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        ser = PasswordResetVerifySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        email = ser.validated_data["email"].strip().lower()
        otp = ser.validated_data["otp"]

        payload, err = _consume_otp_check(email, otp)
        if err is not None:
            return err

        assert payload is not None
        payload["verified"] = True
        cache.set(_cache_key(email), payload, OTP_TTL_SECONDS)
        return Response(
            {"detail": "Code verified. You can set a new password."},
            status=status.HTTP_200_OK,
        )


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

        payload, err = _consume_otp_check(email, otp)
        if err is not None:
            return err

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

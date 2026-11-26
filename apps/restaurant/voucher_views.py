from rest_framework import permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.tenancy import HEADER_RESTAURANT_ID
from apps.restaurant.models import Restaurant

from .voucher_serializers import PublicVoucherSerializer
from .vouchers import (
    is_guest_account,
    live_vouchers_queryset,
    validate_voucher_for_subtotal,
)


def _resolve_restaurant_id(request) -> int | None:
    header_raw = request.META.get(HEADER_RESTAURANT_ID) or request.headers.get(
        "X-Restaurant-Id"
    )
    query_raw = request.query_params.get("restaurant_id")
    for raw in (header_raw, query_raw):
        if raw in (None, "", 0, "0"):
            continue
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None
    return None


class PublicVoucherListView(APIView):
    """
    GET /api/vouchers/
    Live (active + in-date) promo codes for the tenant — used by guest app banners.
    """

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        restaurant_id = _resolve_restaurant_id(request)
        if restaurant_id is None:
            return Response(
                {"detail": "restaurant_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not Restaurant.objects.filter(pk=restaurant_id, is_active=True).exists():
            return Response(
                {"detail": "Restaurant not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        audience = (request.query_params.get("audience") or "").strip().lower()
        if audience == "customer":
            for_guest = False
        elif audience == "guest":
            for_guest = True
        else:
            for_guest = is_guest_account(request.user)

        qs = live_vouchers_queryset(restaurant_id, for_guest=for_guest)
        return Response(PublicVoucherSerializer(qs, many=True).data)


class VoucherValidateView(APIView):
    """
    POST /api/vouchers/validate/
    Body: { code, subtotal, restaurant_id? }

    Codes only apply to the restaurant that owns them. Cross-tenant
    redemption is rejected — Restaurant A's WELCOME10 never discounts
    Restaurant B's cart.
    """

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        code = (request.data.get("code") or "").strip()
        subtotal = request.data.get("subtotal", 0)

        header_raw = request.META.get(HEADER_RESTAURANT_ID) or request.headers.get(
            "X-Restaurant-Id"
        )
        body_raw = request.data.get("restaurant_id")

        restaurant_id = None
        for raw in (header_raw, body_raw):
            if raw in (None, "", 0, "0"):
                continue
            try:
                restaurant_id = int(raw)
                break
            except (TypeError, ValueError):
                return Response(
                    {"detail": "Invalid restaurant_id."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # Prefer header tenant; if both sent they must agree
        if header_raw not in (None, "", 0, "0") and body_raw not in (None, "", 0, "0"):
            try:
                if int(header_raw) != int(body_raw):
                    return Response(
                        {
                            "detail": (
                                "restaurant_id must match the active restaurant "
                                "(X-Restaurant-Id)."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            except (TypeError, ValueError):
                return Response(
                    {"detail": "Invalid restaurant_id."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if restaurant_id is None:
            return Response(
                {"detail": "restaurant_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not Restaurant.objects.filter(pk=restaurant_id, is_active=True).exists():
            return Response(
                {"detail": "Restaurant not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            voucher, discount = validate_voucher_for_subtotal(
                restaurant_id=restaurant_id,
                code=code,
                subtotal=subtotal,
                user=request.user,
            )
        except ValidationError as exc:
            detail = exc.detail
            msg = detail
            if isinstance(detail, dict) and "code" in detail:
                msg = detail["code"]
            if isinstance(msg, list):
                msg = msg[0]
            return Response(
                {
                    "code": code.upper(),
                    "discount_amount": 0,
                    "message": str(msg),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        percent = (
            float(voucher.discount_value)
            if voucher.discount_type == voucher.DiscountType.PERCENT
            else None
        )
        return Response(
            {
                "code": voucher.code,
                "discount_amount": float(discount),
                "discount_percent": percent,
                "discount_type": voucher.discount_type,
                "message": voucher.description
                or f"Voucher applied — Rs. {discount} off.",
            }
        )

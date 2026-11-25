from django.utils import timezone
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.accounts.tenancy import (
    KANBAN_ROLES,
    active_memberships,
    is_platform_admin,
    resolve_restaurant,
)
from apps.orders.models import Order
from .media import ALLOWED_PROOF_TYPES, MAX_PROOF_BYTES
from .models import Payment, get_payment_settings
from .serializers import PaymentSerializer, PaymentCreateSerializer
from .gateways.cod import CODGateway
from .gateways.jazzcash import JazzCashGateway
from .gateways.easypaisa import EasyPaisaGateway
from .gateways.manual_transfer import ManualTransferGateway


def build_gateway(method: str, payment_settings):
    if method == Payment.Method.COD:
        return CODGateway()
    if method == Payment.Method.JAZZCASH:
        return JazzCashGateway(payment_settings)
    if method == Payment.Method.EASYPAISA:
        return EasyPaisaGateway(payment_settings)
    if method in Payment.TRANSFER_METHODS:
        return ManualTransferGateway(payment_settings, method)
    return None


class PaymentViewSet(viewsets.GenericViewSet):
    """Payment initiation, verification, and staff confirmation."""

    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        user = self.request.user
        if is_platform_admin(user):
            return Payment.objects.none()

        staff_ms = active_memberships(user).filter(role__in=KANBAN_ROLES)
        if staff_ms.exists():
            restaurant, _ = resolve_restaurant(
                self.request, required_roles=KANBAN_ROLES
            )
            return Payment.objects.filter(order__restaurant=restaurant)
        return Payment.objects.filter(order__customer=user)

    def _save_proof_image(self, payment: Payment, upload) -> None:
        if upload is None:
            return
        content_type = (getattr(upload, "content_type", None) or "").lower()
        if content_type and content_type not in ALLOWED_PROOF_TYPES:
            raise ValueError("Only JPEG, PNG, WebP, or GIF images are allowed.")
        if upload.size and upload.size > MAX_PROOF_BYTES:
            raise ValueError("Proof image must be 8 MB or smaller.")
        payment.proof_image = upload
        payment.save(update_fields=["proof_image"])

    @action(detail=False, methods=["post"])
    def initiate(self, request):
        """Start a payment for an order."""
        data = request.data
        # Multipart may send order_id as string
        serializer = PaymentCreateSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        order_id = serializer.validated_data["order_id"]
        method = serializer.validated_data["method"]
        transfer_reference = serializer.validated_data.get("transfer_reference", "")

        try:
            order = Order.objects.select_related("restaurant").get(
                id=order_id, customer=request.user
            )
        except Order.DoesNotExist:
            return Response(
                {"error": "Order not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if hasattr(order, "payment"):
            # Recovery path: return existing pending payment (and wallet redirect).
            existing = order.payment
            response_data = PaymentSerializer(
                existing, context={"request": request}
            ).data
            redirect = None
            if isinstance(existing.gateway_response, dict):
                redirect = existing.gateway_response.get("redirect_url")
            if redirect:
                response_data["redirect_url"] = redirect
            if existing.status == Payment.Status.PENDING:
                return Response(response_data, status=status.HTTP_200_OK)
            return Response(
                {"error": "Payment already exists for this order."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pay_settings = get_payment_settings(order.restaurant)
        if pay_settings.restaurant_id != order.restaurant_id:
            pay_settings.restaurant = order.restaurant
        if not pay_settings.method_ready(method):
            return Response(
                {
                    "error": (
                        f"{method} is not available for this restaurant. "
                        "Configure payment settings or choose another method."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        gateway = build_gateway(method, pay_settings)
        if not gateway:
            return Response(
                {"error": f"Unsupported payment method: {method}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        result = gateway.initiate_payment(
            order,
            float(order.total),
            transfer_reference=transfer_reference,
        )

        is_transfer = method in Payment.TRANSFER_METHODS
        payment = Payment.objects.create(
            order=order,
            method=method,
            amount=order.total,
            transaction_id=result.get("transaction_id", ""),
            status=(
                Payment.Status.COMPLETED
                if method == Payment.Method.COD
                else Payment.Status.PENDING
            ),
            gateway_response=result,
        )

        if method == Payment.Method.COD:
            payment.paid_at = timezone.now()
            payment.save(update_fields=["paid_at"])

        proof = request.FILES.get("proof_image") or request.FILES.get("file")
        if proof is not None:
            if not is_transfer:
                return Response(
                    {"error": "Proof images are only allowed for wallet transfers."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                self._save_proof_image(payment, proof)
            except ValueError as exc:
                payment.delete()
                return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        response_data = PaymentSerializer(
            payment, context={"request": request}
        ).data
        if result.get("redirect_url"):
            response_data["redirect_url"] = result["redirect_url"]
        return Response(response_data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"])
    def verify(self, request):
        """Verify a payment after gateway callback."""
        transaction_id = request.data.get("transaction_id")
        if not transaction_id:
            return Response(
                {"error": "transaction_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payment = Payment.objects.select_related("order__restaurant").get(
                transaction_id=transaction_id
            )
        except Payment.DoesNotExist:
            return Response(
                {"error": "Payment not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if payment.is_transfer:
            return Response(
                {
                    "error": (
                        "Manual transfers cannot be auto-verified. "
                        "Restaurant staff must confirm payment."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        pay_settings = get_payment_settings(payment.order.restaurant)
        gateway = build_gateway(payment.method, pay_settings)
        if not gateway:
            return Response(
                {"error": "Unsupported payment method."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        result = gateway.verify_payment(transaction_id)

        if result.get("success") and result.get("status") == "completed":
            payment.status = Payment.Status.COMPLETED
            payment.paid_at = timezone.now()
            payment.gateway_response = result.get("gateway_response", {})
            payment.save()

        return Response(
            PaymentSerializer(payment, context={"request": request}).data
        )

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        """Staff marks a manual wallet transfer as received."""
        restaurant, _ = resolve_restaurant(request, required_roles=KANBAN_ROLES)
        try:
            payment = Payment.objects.select_related("order").get(
                pk=pk, order__restaurant=restaurant
            )
        except Payment.DoesNotExist:
            return Response(
                {"error": "Payment not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not payment.is_transfer:
            return Response(
                {"error": "Only manual wallet transfers can be confirmed this way."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if payment.status != Payment.Status.PENDING:
            return Response(
                {"error": f"Payment is already {payment.status}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        note = (request.data.get("note") or "").strip()
        response = dict(payment.gateway_response or {})
        response["staff_confirmed"] = True
        response["confirmed_by"] = request.user.id
        if note:
            response["staff_note"] = note

        payment.status = Payment.Status.COMPLETED
        payment.paid_at = timezone.now()
        payment.gateway_response = response
        payment.save(
            update_fields=["status", "paid_at", "gateway_response"]
        )

        return Response(
            PaymentSerializer(payment, context={"request": request}).data
        )

    @action(detail=True, methods=["post"], url_path="attach-proof")
    def attach_proof(self, request, pk=None):
        """Customer attaches/replaces a screenshot on their pending transfer."""
        try:
            payment = Payment.objects.select_related("order").get(
                pk=pk, order__customer=request.user
            )
        except Payment.DoesNotExist:
            return Response(
                {"error": "Payment not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not payment.is_transfer:
            return Response(
                {"error": "Proof images are only allowed for wallet transfers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if payment.status != Payment.Status.PENDING:
            return Response(
                {"error": "Only pending transfers can accept a new proof image."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        proof = request.FILES.get("proof_image") or request.FILES.get("file")
        if proof is None:
            return Response(
                {"error": "No proof image provided."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reference = (request.data.get("transfer_reference") or "").strip()
        if reference:
            payment.transaction_id = reference
            response = dict(payment.gateway_response or {})
            response["transfer_reference"] = reference
            payment.gateway_response = response
            payment.save(update_fields=["transaction_id", "gateway_response"])

        try:
            self._save_proof_image(payment, proof)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            PaymentSerializer(payment, context={"request": request}).data
        )

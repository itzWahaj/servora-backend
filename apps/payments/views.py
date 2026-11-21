from django.utils import timezone
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.orders.models import Order
from .models import Payment, get_payment_settings
from .serializers import PaymentSerializer, PaymentCreateSerializer
from .gateways.cod import CODGateway
from .gateways.jazzcash import JazzCashGateway
from .gateways.easypaisa import EasyPaisaGateway


def build_gateway(method: str, payment_settings):
    if method == Payment.Method.COD:
        return CODGateway()
    if method == Payment.Method.JAZZCASH:
        return JazzCashGateway(payment_settings)
    if method == Payment.Method.EASYPAISA:
        return EasyPaisaGateway(payment_settings)
    return None


class PaymentViewSet(viewsets.GenericViewSet):
    """Payment initiation and verification."""

    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        from apps.accounts.tenancy import (
            KANBAN_ROLES,
            active_memberships,
            is_platform_admin,
            resolve_restaurant,
        )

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

    @action(detail=False, methods=["post"])
    def initiate(self, request):
        """Start a payment for an order."""
        serializer = PaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        order_id = serializer.validated_data["order_id"]
        method = serializer.validated_data["method"]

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
            return Response(
                {"error": "Payment already exists for this order."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pay_settings = get_payment_settings(order.restaurant)
        # Ensure restaurant is available for dynamic return URLs
        if pay_settings.restaurant_id != order.restaurant_id:
            pay_settings.restaurant = order.restaurant
        if not pay_settings.method_ready(method):
            return Response(
                {
                    "error": (
                        f"{method} is not available for this restaurant. "
                        "Configure merchant credentials or choose another method."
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

        result = gateway.initiate_payment(order, float(order.total))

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

        response_data = PaymentSerializer(payment).data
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

        return Response(PaymentSerializer(payment).data)

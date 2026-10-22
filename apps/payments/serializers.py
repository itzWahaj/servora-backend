from rest_framework import serializers

from .models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    method_display = serializers.CharField(source="get_method_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Payment
        fields = (
            "id", "order", "method", "method_display", "status",
            "status_display", "amount", "transaction_id", "paid_at",
        )
        read_only_fields = ("id", "transaction_id", "paid_at")


class PaymentCreateSerializer(serializers.Serializer):
    """Initiate payment for an order."""
    order_id = serializers.IntegerField()
    method = serializers.ChoiceField(choices=Payment.Method.choices)

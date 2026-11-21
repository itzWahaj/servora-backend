from rest_framework import serializers

from .media import absolute_file_url
from .models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    method_display = serializers.CharField(source="get_method_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    proof_image_url = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = (
            "id",
            "order",
            "method",
            "method_display",
            "status",
            "status_display",
            "amount",
            "transaction_id",
            "proof_image_url",
            "paid_at",
            "gateway_response",
        )
        read_only_fields = (
            "id",
            "transaction_id",
            "paid_at",
            "proof_image_url",
            "gateway_response",
        )

    def get_proof_image_url(self, obj):
        request = self.context.get("request")
        return absolute_file_url(obj.proof_image, request)


class PaymentCreateSerializer(serializers.Serializer):
    """Initiate payment for an order."""

    order_id = serializers.IntegerField()
    method = serializers.ChoiceField(choices=Payment.Method.choices)
    transfer_reference = serializers.CharField(
        required=False, allow_blank=True, max_length=255
    )

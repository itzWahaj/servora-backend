from rest_framework import serializers

from .models import RestaurantTable


class RestaurantTableSerializer(serializers.ModelSerializer):
    class Meta:
        model = RestaurantTable
        fields = (
            "id",
            "label",
            "is_active",
            "sort_order",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class RestaurantTableWriteSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=40, required=False)
    is_active = serializers.BooleanField(required=False)
    sort_order = serializers.IntegerField(required=False, min_value=0)

    def validate_label(self, value):
        label = (value or "").strip()
        if not label:
            raise serializers.ValidationError("Label is required.")
        return label

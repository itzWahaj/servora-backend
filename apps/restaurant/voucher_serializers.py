from decimal import Decimal

from rest_framework import serializers

from .models import Voucher


class VoucherSerializer(serializers.ModelSerializer):
    """Read payload for restaurant-admin voucher list/detail."""

    restaurant_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Voucher
        fields = (
            "id",
            "restaurant_id",
            "code",
            "description",
            "discount_type",
            "discount_value",
            "max_discount",
            "min_subtotal",
            "max_uses",
            "uses_count",
            "is_active",
            "allow_guests",
            "allow_customers",
            "valid_from",
            "valid_until",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "restaurant_id",
            "uses_count",
            "created_at",
            "updated_at",
        )


class PublicVoucherSerializer(serializers.ModelSerializer):
    """Guest-facing live promo payload (no usage internals)."""

    restaurant_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Voucher
        fields = (
            "id",
            "restaurant_id",
            "code",
            "description",
            "discount_type",
            "discount_value",
            "max_discount",
            "min_subtotal",
            "allow_guests",
            "allow_customers",
            "valid_until",
        )
        read_only_fields = fields


class VoucherWriteSerializer(serializers.Serializer):
    """Create/update payload — restaurant is taken from tenant context, never the body."""

    code = serializers.CharField(max_length=40, required=False)
    description = serializers.CharField(
        max_length=200, required=False, allow_blank=True, default=""
    )
    discount_type = serializers.ChoiceField(
        choices=Voucher.DiscountType.choices, required=False
    )
    discount_value = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, min_value=Decimal("0.01")
    )
    max_discount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True,
        min_value=Decimal("0.01"),
    )
    min_subtotal = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        min_value=Decimal("0"),
    )
    max_uses = serializers.IntegerField(
        required=False, allow_null=True, min_value=1
    )
    is_active = serializers.BooleanField(required=False)
    allow_guests = serializers.BooleanField(required=False)
    allow_customers = serializers.BooleanField(required=False)
    valid_from = serializers.DateTimeField(required=False, allow_null=True)
    valid_until = serializers.DateTimeField(required=False, allow_null=True)

    def validate_code(self, value):
        cleaned = (value or "").strip().upper()
        if not cleaned:
            raise serializers.ValidationError("Code is required.")
        if " " in cleaned:
            raise serializers.ValidationError("Code cannot contain spaces.")
        return cleaned

    def validate(self, attrs):
        discount_type = attrs.get("discount_type")
        discount_value = attrs.get("discount_value")
        # On create both are required; on partial update only validate when present
        creating = self.context.get("creating", False)
        if creating:
            if not attrs.get("code"):
                raise serializers.ValidationError({"code": "This field is required."})
            if discount_type is None:
                raise serializers.ValidationError(
                    {"discount_type": "This field is required."}
                )
            if discount_value is None:
                raise serializers.ValidationError(
                    {"discount_value": "This field is required."}
                )

        dtype = discount_type
        dval = discount_value
        if dtype is None and self.instance is not None:
            dtype = self.instance.discount_type
        if dval is None and self.instance is not None:
            dval = self.instance.discount_value

        if dtype == Voucher.DiscountType.PERCENT and dval is not None:
            if dval > Decimal("100"):
                raise serializers.ValidationError(
                    {"discount_value": "Percent discount cannot exceed 100."}
                )

        valid_from = attrs.get("valid_from", getattr(self.instance, "valid_from", None))
        valid_until = attrs.get(
            "valid_until", getattr(self.instance, "valid_until", None)
        )
        if "valid_from" in attrs or "valid_until" in attrs:
            if valid_from and valid_until and valid_from > valid_until:
                raise serializers.ValidationError(
                    {"valid_until": "Must be after valid_from."}
                )

        if creating or "allow_guests" in attrs or "allow_customers" in attrs:
            allow_guests = attrs.get(
                "allow_guests",
                True if creating else getattr(self.instance, "allow_guests", True),
            )
            allow_customers = attrs.get(
                "allow_customers",
                True
                if creating
                else getattr(self.instance, "allow_customers", True),
            )
            if not allow_guests and not allow_customers:
                raise serializers.ValidationError(
                    {
                        "allow_customers": (
                            "Enable Guests, Customers, or both."
                        )
                    }
                )
        return attrs

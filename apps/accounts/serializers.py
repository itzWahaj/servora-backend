from django.contrib.auth import get_user_model
from djoser.serializers import UserCreateSerializer as DjoserUserCreateSerializer
from rest_framework import serializers

from apps.orders.models import Order
from .models import CustomerProfile, StaffProfile, Address, FavoriteItem, DevicePushToken

User = get_user_model()


class UserCreateSerializer(DjoserUserCreateSerializer):
    """Custom user creation serializer — adds full_name and phone."""

    full_name = serializers.CharField(write_only=True, required=True)

    class Meta(DjoserUserCreateSerializer.Meta):
        model = User
        fields = ("id", "email", "phone", "password", "full_name", "role")
        extra_kwargs = {
            **getattr(DjoserUserCreateSerializer.Meta, "extra_kwargs", {}),
            "email": {
                "error_messages": {
                    "unique": (
                        "An account with this email already exists. Sign in instead."
                    ),
                }
            },
            "phone": {
                "error_messages": {
                    "unique": (
                        "This phone number is already registered with another account."
                    ),
                }
            },
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Drop default UniqueValidator on phone so validate_phone can name the
        # existing email ("…already registered with user@x.com").
        phone_field = self.fields.get("phone")
        if phone_field is not None:
            phone_field.validators = [
                v
                for v in phone_field.validators
                if v.__class__.__name__ != "UniqueValidator"
            ]

    def validate_email(self, value):
        email = (value or "").strip().lower()
        if not email:
            raise serializers.ValidationError("Email is required.")
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError(
                "An account with this email already exists. Sign in instead."
            )
        return email

    def validate_phone(self, value):
        phone = (value or "").strip()
        if not phone:
            return phone
        existing = User.objects.filter(phone=phone).first()
        if existing:
            if existing.email:
                raise serializers.ValidationError(
                    f"This phone number is already registered with {existing.email}."
                )
            raise serializers.ValidationError(
                "This phone number is already registered. Sign in or use a different number."
            )
        return phone

    def validate_role(self, value):
        # Public signup is customers only; staff/owners are provisioned by platform/ops.
        if value and value != User.Role.CUSTOMER:
            raise serializers.ValidationError(
                "Only customer self-registration is allowed."
            )
        return User.Role.CUSTOMER

    def perform_create(self, validated_data):
        full_name = validated_data.pop("full_name", "")
        validated_data["role"] = User.Role.CUSTOMER
        user = super().perform_create(validated_data)
        CustomerProfile.objects.create(user=user, full_name=full_name)
        return user


class CustomerProfileSerializer(serializers.ModelSerializer):
    loyalty_tier = serializers.CharField(read_only=True)
    orders_count = serializers.SerializerMethodField()
    lifetime_spend = serializers.SerializerMethodField()
    favorites_count = serializers.SerializerMethodField()

    class Meta:
        model = CustomerProfile
        fields = (
            "full_name",
            "avatar_url",
            "date_of_birth",
            "loyalty_points",
            "loyalty_tier",
            "orders_count",
            "lifetime_spend",
            "favorites_count",
        )
        read_only_fields = ("loyalty_points",)

    def get_orders_count(self, obj):
        return Order.objects.filter(
            customer=obj.user, status=Order.Status.DELIVERED
        ).count()

    def get_lifetime_spend(self, obj):
        from django.db.models import Sum

        total = (
            Order.objects.filter(
                customer=obj.user, status=Order.Status.DELIVERED
            ).aggregate(s=Sum("total"))["s"]
            or 0
        )
        return float(total)

    def get_favorites_count(self, obj):
        return FavoriteItem.objects.filter(user=obj.user).count()


class StaffProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = StaffProfile
        fields = ("full_name", "staff_role")


class UserSerializer(serializers.ModelSerializer):
    """User serializer — includes profile data based on role."""

    customer_profile = CustomerProfileSerializer(read_only=True)
    staff_profile = StaffProfileSerializer(read_only=True)
    has_usable_password = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id", "email", "phone", "role", "is_active",
            "created_at", "customer_profile", "staff_profile",
            "has_usable_password",
        )
        read_only_fields = (
            "id", "email", "role", "created_at", "has_usable_password",
        )

    def get_has_usable_password(self, obj) -> bool:
        return bool(obj.has_usable_password())

    def validate_phone(self, value):
        phone = (value or "").strip()
        if not phone:
            return None
        qs = User.objects.filter(phone=phone)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        existing = qs.first()
        if existing:
            raise serializers.ValidationError(
                f"This phone number is already registered with {existing.email}."
            )
        return phone


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = (
            "id", "label", "address_line_1", "address_line_2",
            "city", "latitude", "longitude", "is_default",
        )
        read_only_fields = ("id",)

    def validate_latitude(self, value):
        if value is None:
            return value
        return round(float(value), 6)

    def validate_longitude(self, value):
        if value is None:
            return value
        return round(float(value), 6)

    def create(self, validated_data):
        validated_data["user"] = self.context["request"].user
        return super().create(validated_data)


class FavoriteItemSerializer(serializers.ModelSerializer):
    menu_item_id = serializers.IntegerField(read_only=True)
    menu_item_name = serializers.CharField(source="menu_item.name", read_only=True)

    class Meta:
        model = FavoriteItem
        fields = ("id", "menu_item", "menu_item_id", "menu_item_name", "created_at")
        read_only_fields = ("id", "created_at", "menu_item_id", "menu_item_name")


class FavoriteToggleSerializer(serializers.Serializer):
    menu_item_id = serializers.IntegerField()


class DevicePushTokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=255)
    platform = serializers.CharField(required=False, allow_blank=True, default="unknown")
    provider = serializers.CharField(required=False, allow_blank=True, default="expo")

    def validate_token(self, value):
        cleaned = (value or "").strip()
        if len(cleaned) < 8:
            raise serializers.ValidationError("Invalid push token.")
        return cleaned

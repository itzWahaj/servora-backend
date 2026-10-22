from django.contrib.auth import get_user_model
from djoser.serializers import UserCreateSerializer as DjoserUserCreateSerializer
from rest_framework import serializers

from .models import CustomerProfile, StaffProfile, Address

User = get_user_model()


class UserCreateSerializer(DjoserUserCreateSerializer):
    """Custom user creation serializer — adds full_name and phone."""

    full_name = serializers.CharField(write_only=True, required=True)

    class Meta(DjoserUserCreateSerializer.Meta):
        model = User
        fields = ("id", "email", "phone", "password", "full_name", "role")

    def perform_create(self, validated_data):
        full_name = validated_data.pop("full_name", "")
        user = super().perform_create(validated_data)
        # Create corresponding profile based on role
        if user.role == User.Role.CUSTOMER:
            CustomerProfile.objects.create(user=user, full_name=full_name)
        else:
            StaffProfile.objects.create(user=user, full_name=full_name)
        return user


class CustomerProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerProfile
        fields = ("full_name", "avatar_url", "date_of_birth")


class StaffProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = StaffProfile
        fields = ("full_name", "staff_role")


class UserSerializer(serializers.ModelSerializer):
    """User serializer — includes profile data based on role."""

    customer_profile = CustomerProfileSerializer(read_only=True)
    staff_profile = StaffProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = (
            "id", "email", "phone", "role", "is_active",
            "created_at", "customer_profile", "staff_profile",
        )
        read_only_fields = ("id", "email", "role", "created_at")


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = (
            "id", "label", "address_line_1", "address_line_2",
            "city", "latitude", "longitude", "is_default",
        )
        read_only_fields = ("id",)

    def create(self, validated_data):
        validated_data["user"] = self.context["request"].user
        return super().create(validated_data)

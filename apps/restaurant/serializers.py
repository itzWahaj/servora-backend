from rest_framework import serializers

from .models import Restaurant


class RestaurantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Restaurant
        fields = (
            "id", "name", "slug", "description", "phone", "email",
            "address", "website", "facebook_url", "instagram_url", "maps_url",
            "logo_url", "cover_image_url", "operating_hours",
            "android_apk_url", "android_app_version", "android_package_name",
            "is_active", "is_accepting_orders", "delivery_fee",
            "min_order_amount", "delivery_radius_km",
            "estimated_delivery_minutes", "tax_rate", "digital_tax_rate",
        )
        read_only_fields = (
            "id",
            "slug",
            # APK is platform-admin only (POST /api/platform/restaurants/{id}/android-apk/)
            "android_apk_url",
            "android_app_version",
            "android_package_name",
        )


class RestaurantPublicSerializer(serializers.ModelSerializer):
    """Slim serializer for customer-facing views."""

    class Meta:
        model = Restaurant
        fields = (
            "id", "name", "slug", "description", "phone",
            "address", "website", "facebook_url", "instagram_url", "maps_url",
            "logo_url", "cover_image_url", "operating_hours",
            "android_apk_url", "android_app_version", "android_package_name",
            "is_accepting_orders", "delivery_fee", "min_order_amount",
            "estimated_delivery_minutes", "tax_rate", "digital_tax_rate",
        )

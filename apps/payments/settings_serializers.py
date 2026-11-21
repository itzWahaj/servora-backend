from rest_framework import serializers

from .models import RestaurantPaymentSettings


def _mask_secret(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if len(value) <= 4:
        return "••••"
    return f"{'•' * max(4, len(value) - 4)}{value[-4:]}"


class RestaurantPaymentSettingsSerializer(serializers.ModelSerializer):
    """Masked read of per-tenant payment credentials."""

    jazzcash_configured = serializers.BooleanField(read_only=True)
    easypaisa_configured = serializers.BooleanField(read_only=True)
    available_methods = serializers.SerializerMethodField()
    jazzcash_password_masked = serializers.SerializerMethodField()
    jazzcash_integrity_salt_masked = serializers.SerializerMethodField()
    easypaisa_hash_key_masked = serializers.SerializerMethodField()

    class Meta:
        model = RestaurantPaymentSettings
        fields = (
            "jazzcash_enabled",
            "jazzcash_merchant_id",
            "jazzcash_password_masked",
            "jazzcash_integrity_salt_masked",
            "jazzcash_configured",
            "easypaisa_enabled",
            "easypaisa_store_id",
            "easypaisa_hash_key_masked",
            "easypaisa_configured",
            "available_methods",
            "updated_at",
        )
        read_only_fields = fields

    def get_available_methods(self, obj):
        return obj.available_methods()

    def get_jazzcash_password_masked(self, obj):
        return _mask_secret(obj.jazzcash_password)

    def get_jazzcash_integrity_salt_masked(self, obj):
        return _mask_secret(obj.jazzcash_integrity_salt)

    def get_easypaisa_hash_key_masked(self, obj):
        return _mask_secret(obj.easypaisa_hash_key)


class RestaurantPaymentSettingsUpdateSerializer(serializers.Serializer):
    jazzcash_enabled = serializers.BooleanField(required=False)
    jazzcash_merchant_id = serializers.CharField(
        required=False, allow_blank=True, max_length=100
    )
    # Blank = keep existing secret
    jazzcash_password = serializers.CharField(
        required=False, allow_blank=True, max_length=255
    )
    jazzcash_integrity_salt = serializers.CharField(
        required=False, allow_blank=True, max_length=255
    )
    easypaisa_enabled = serializers.BooleanField(required=False)
    easypaisa_store_id = serializers.CharField(
        required=False, allow_blank=True, max_length=100
    )
    easypaisa_hash_key = serializers.CharField(
        required=False, allow_blank=True, max_length=255
    )

    def apply(self, settings: RestaurantPaymentSettings) -> RestaurantPaymentSettings:
        data = self.validated_data
        if "jazzcash_enabled" in data:
            settings.jazzcash_enabled = data["jazzcash_enabled"]
        if "jazzcash_merchant_id" in data:
            settings.jazzcash_merchant_id = data["jazzcash_merchant_id"].strip()
        if data.get("jazzcash_password"):
            settings.jazzcash_password = data["jazzcash_password"].strip()
        if data.get("jazzcash_integrity_salt"):
            settings.jazzcash_integrity_salt = data["jazzcash_integrity_salt"].strip()
        if "easypaisa_enabled" in data:
            settings.easypaisa_enabled = data["easypaisa_enabled"]
        if "easypaisa_store_id" in data:
            settings.easypaisa_store_id = data["easypaisa_store_id"].strip()
        if data.get("easypaisa_hash_key"):
            settings.easypaisa_hash_key = data["easypaisa_hash_key"].strip()
        settings.save()
        return settings

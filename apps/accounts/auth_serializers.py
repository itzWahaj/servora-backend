"""JWT login serializers with clear, field-level error messages."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.settings import api_settings

User = get_user_model()


class ClearTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Distinguish missing account vs wrong password instead of the generic
    SimpleJWT "No active account found with the given credentials" message.
    """

    def validate(self, attrs):
        email = (attrs.get(self.username_field) or "").strip()
        password = attrs.get("password") or ""

        if not email:
            raise serializers.ValidationError({"email": "Email is required."})
        if not password:
            raise serializers.ValidationError({"password": "Password is required."})

        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            raise serializers.ValidationError(
                {
                    "email": "No account found with this email. Create an account first."
                }
            )

        if not user.check_password(password):
            raise serializers.ValidationError(
                {
                    "password": "Incorrect password. Try again or use Forgot password."
                }
            )

        if not api_settings.USER_AUTHENTICATION_RULE(user):
            raise serializers.ValidationError(
                {
                    "email": "This account is disabled. Contact the restaurant for help."
                }
            )

        refresh = self.get_token(user)
        data = {
            "refresh": str(refresh),
            "access": str(refresh.access_token),
        }

        if api_settings.UPDATE_LAST_LOGIN:
            update_last_login(None, user)

        return data

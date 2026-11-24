from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import DevicePushToken
from .serializers import DevicePushTokenSerializer


class DeviceRegisterView(APIView):
    """
    POST /api/accounts/devices/
    Body: { token, platform?, provider? }
    Upserts the Expo/FCM token for the signed-in user.
    """

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = DevicePushTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        token = data["token"].strip()
        platform = (data.get("platform") or DevicePushToken.Platform.UNKNOWN).lower()
        if platform not in DevicePushToken.Platform.values:
            platform = DevicePushToken.Platform.UNKNOWN
        provider = (data.get("provider") or DevicePushToken.Provider.EXPO).lower()
        if provider not in DevicePushToken.Provider.values:
            provider = DevicePushToken.Provider.EXPO

        device, created = DevicePushToken.objects.update_or_create(
            user=request.user,
            token=token,
            defaults={
                "platform": platform,
                "provider": provider,
                "is_active": True,
            },
        )
        # Same physical token on another account → reassign to current user
        DevicePushToken.objects.filter(token=token).exclude(pk=device.pk).update(
            is_active=False
        )

        return Response(
            {
                "id": device.id,
                "token": device.token,
                "platform": device.platform,
                "provider": device.provider,
                "created": created,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

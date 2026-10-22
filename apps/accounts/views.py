from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Address, CustomerProfile
from .serializers import AddressSerializer, CustomerProfileSerializer


class AddressViewSet(viewsets.ModelViewSet):
    """CRUD for user delivery addresses."""

    serializer_class = AddressSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Address.objects.filter(user=self.request.user)

    @action(detail=True, methods=["post"])
    def set_default(self, request, pk=None):
        """Set an address as the default delivery address."""
        address = self.get_object()
        address.is_default = True
        address.save()
        return Response(AddressSerializer(address).data)


class CustomerProfileViewSet(viewsets.GenericViewSet):
    """View and update the current customer's profile."""

    serializer_class = CustomerProfileSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        profile, _ = CustomerProfile.objects.get_or_create(
            user=self.request.user,
            defaults={"full_name": self.request.user.email.split("@")[0]},
        )
        return profile

    @action(detail=False, methods=["get", "patch"])
    def me(self, request):
        profile = self.get_object()
        if request.method == "PATCH":
            serializer = self.get_serializer(profile, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)
        return Response(self.get_serializer(profile).data)

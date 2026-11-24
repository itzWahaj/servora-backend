"""Current user + restaurant memberships payload."""

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import UserSerializer
from .tenancy import active_memberships, is_platform_admin, membership_payload


class MeView(APIView):
    """
    GET /api/accounts/me/

    Platform admin → role + empty memberships
    Restaurant user → role + memberships (branding / active location / kanban context)
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        payload = UserSerializer(user).data
        if is_platform_admin(user):
            payload["memberships"] = []
            payload["is_platform_admin"] = True
            return Response(payload)

        memberships = active_memberships(user)
        payload["memberships"] = [membership_payload(m) for m in memberships]
        payload["is_platform_admin"] = False
        # Convenience: single-tenant staff get active_restaurant
        staff = [
            m
            for m in memberships
            if m.role
            in ("owner", "admin", "kitchen", "waiter", "delivery")
        ]
        if len(staff) == 1:
            payload["active_restaurant"] = membership_payload(staff[0])
        else:
            payload["active_restaurant"] = None
        return Response(payload)

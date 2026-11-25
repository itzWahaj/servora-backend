"""Current user + restaurant memberships payload."""

from django.contrib.auth import get_user_model
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import UserSerializer
from .tenancy import active_memberships, is_platform_admin, membership_payload

User = get_user_model()


class MeView(APIView):
    """
    GET /api/accounts/me/
    DELETE /api/accounts/me/  — delete own account (password or Google confirm)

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

    def delete(self, request):
        """
        Delete the signed-in customer account.
        - Password accounts: require current_password
        - Google / unusable-password accounts: require confirm=true
        """
        user = request.user
        if is_platform_admin(user) or user.role in (
            User.Role.ADMIN,
            User.Role.STAFF,
            User.Role.PLATFORM_ADMIN,
        ):
            return Response(
                {"detail": "Staff accounts cannot be deleted from the app."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if user.has_usable_password():
            password = (request.data.get("current_password") or "").strip()
            if not password or not user.check_password(password):
                return Response(
                    {"detail": "Current password is incorrect."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            confirm = request.data.get("confirm")
            if confirm is not True and str(confirm).lower() not in ("1", "true", "yes"):
                return Response(
                    {
                        "detail": (
                            "Confirm account deletion with confirm=true "
                            "(Google accounts have no password)."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        user.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

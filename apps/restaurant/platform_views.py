"""Platform super-admin APIs — provision, operate, and audit tenants."""

from __future__ import annotations

from datetime import timedelta
import uuid as uuid_mod

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import get_valid_filename, slugify
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import RestaurantMembership, StaffProfile
from apps.accounts.permissions import IsPlatformAdmin
from apps.menu.models import Category, MenuItem
from apps.orders.models import Order
from apps.restaurant.apk_upload import (
    cleanup_apk_chunks,
    assemble_apk_chunks_to_path,
    save_android_apk,
    save_apk_chunk,
    _DiskUpload,
)
from apps.restaurant.models import PlatformAuditLog, Restaurant
from apps.restaurant.platform_audit import log_platform_action
from apps.restaurant.serializers import RestaurantSerializer

User = get_user_model()


class PlatformProvisionSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    slug = serializers.SlugField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True, default="")
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    address = serializers.CharField(required=False, allow_blank=True, default="")
    description = serializers.CharField(required=False, allow_blank=True, default="")
    owner_email = serializers.EmailField()
    owner_password = serializers.CharField(min_length=8, write_only=True)
    owner_full_name = serializers.CharField(max_length=150, required=False, default="")


class PlatformOwnerSerializer(serializers.Serializer):
    owner_email = serializers.EmailField()
    owner_password = serializers.CharField(
        min_length=8, write_only=True, required=False, allow_blank=True
    )
    owner_full_name = serializers.CharField(max_length=150, min_length=2)
    replace_existing = serializers.BooleanField(default=False)


class PlatformRestaurantUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200, required=False)
    phone = serializers.CharField(required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    address = serializers.CharField(required=False, allow_blank=True)
    description = serializers.CharField(required=False, allow_blank=True)
    website = serializers.URLField(required=False, allow_blank=True)
    facebook_url = serializers.URLField(required=False, allow_blank=True)
    instagram_url = serializers.URLField(required=False, allow_blank=True)
    maps_url = serializers.URLField(required=False, allow_blank=True)
    logo_url = serializers.URLField(required=False, allow_blank=True)
    android_apk_url = serializers.URLField(
        required=False, allow_blank=True, max_length=500
    )
    android_app_version = serializers.CharField(
        required=False, allow_blank=True, max_length=32
    )
    android_package_name = serializers.CharField(
        required=False, allow_blank=True, max_length=200
    )
    delivery_fee = serializers.DecimalField(
        max_digits=8, decimal_places=2, required=False
    )
    min_order_amount = serializers.DecimalField(
        max_digits=8, decimal_places=2, required=False
    )
    delivery_radius_km = serializers.IntegerField(required=False, min_value=0)
    estimated_delivery_minutes = serializers.IntegerField(required=False, min_value=1)
    tax_rate = serializers.DecimalField(max_digits=5, decimal_places=4, required=False)
    digital_tax_rate = serializers.DecimalField(
        max_digits=5, decimal_places=4, required=False
    )
    is_active = serializers.BooleanField(required=False)
    is_accepting_orders = serializers.BooleanField(required=False)


def _enrich_restaurant(restaurant: Restaurant) -> dict:
    owners = RestaurantMembership.objects.filter(
        restaurant=restaurant,
        role=RestaurantMembership.Role.OWNER,
        is_active=True,
    ).select_related("user", "user__staff_profile", "user__customer_profile")
    staff_count = RestaurantMembership.objects.filter(
        restaurant=restaurant,
        is_active=True,
        role__in=[
            RestaurantMembership.Role.OWNER,
            RestaurantMembership.Role.ADMIN,
            RestaurantMembership.Role.KITCHEN,
            RestaurantMembership.Role.DELIVERY,
        ],
    ).count()
    customer_count = RestaurantMembership.objects.filter(
        restaurant=restaurant,
        is_active=True,
        role=RestaurantMembership.Role.CUSTOMER,
    ).count()
    order_stats = Order.objects.filter(restaurant=restaurant).aggregate(
        total_orders=Count("id"),
        active_orders=Count(
            "id",
            filter=Q(
                status__in=[
                    Order.Status.PENDING,
                    Order.Status.CONFIRMED,
                    Order.Status.PREPARING,
                    Order.Status.READY,
                    Order.Status.OUT_FOR_DELIVERY,
                ]
            ),
        ),
        revenue=Sum(
            "total",
            filter=Q(status=Order.Status.DELIVERED),
        ),
    )
    menu_items = MenuItem.objects.filter(category__restaurant=restaurant).count()
    categories = Category.objects.filter(restaurant=restaurant).count()

    from apps.payments.models import get_payment_settings
    from apps.payments.settings_serializers import RestaurantPaymentSettingsSerializer

    payload = RestaurantSerializer(restaurant).data

    def _related_full_name(user) -> str:
        # Return the stored profile name only (no email-local-part fallback).
        # OneToOne reverse access raises DoesNotExist — never use bare getattr.
        try:
            staff = user.staff_profile
            if staff and (staff.full_name or "").strip():
                return staff.full_name.strip()
        except StaffProfile.DoesNotExist:
            pass
        try:
            customer = user.customer_profile
            if customer and (customer.full_name or "").strip():
                return customer.full_name.strip()
        except Exception:
            pass
        return ""

    payload["owners"] = [
        {
            "id": m.user_id,
            "email": m.user.email,
            "role": m.role,
            "full_name": _related_full_name(m.user),
            "phone": (m.user.phone or "").strip(),
            "is_active": bool(m.user.is_active),
        }
        for m in owners
    ]
    payload["stats"] = {
        "staff_count": staff_count,
        "customer_count": customer_count,
        "total_orders": order_stats["total_orders"] or 0,
        "active_orders": order_stats["active_orders"] or 0,
        "revenue": float(order_stats["revenue"] or 0),
        "menu_items": menu_items,
        "categories": categories,
    }
    payload["payment_settings"] = RestaurantPaymentSettingsSerializer(
        get_payment_settings(restaurant)
    ).data
    return payload


class PlatformRestaurantViewSet(viewsets.ViewSet):
    """CRUD + lifecycle for tenants."""

    permission_classes = [IsPlatformAdmin]

    def list(self, request):
        qs = Restaurant.objects.all().order_by("name")
        status_filter = request.query_params.get("status")
        if status_filter == "active":
            qs = qs.filter(is_active=True)
        elif status_filter == "disabled":
            qs = qs.filter(is_active=False)
        elif status_filter == "paused":
            qs = qs.filter(is_active=True, is_accepting_orders=False)
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(
                Q(name__icontains=q)
                | Q(slug__icontains=q)
                | Q(address__icontains=q)
                | Q(email__icontains=q)
            )
        return Response([_enrich_restaurant(r) for r in qs])

    def retrieve(self, request, pk=None):
        restaurant = get_object_or_404(Restaurant, pk=pk)
        payload = _enrich_restaurant(restaurant)
        recent = (
            PlatformAuditLog.objects.filter(restaurant=restaurant)
            .select_related("actor")[:20]
        )
        payload["recent_audit"] = [
            {
                "id": row.id,
                "action": row.action,
                "summary": row.summary,
                "actor_email": row.actor.email if row.actor else None,
                "created_at": row.created_at.isoformat(),
                "metadata": row.metadata,
            }
            for row in recent
        ]
        return Response(payload)

    @transaction.atomic
    def create(self, request):
        ser = PlatformProvisionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        slug = (data.get("slug") or slugify(data["name"]) or "restaurant").strip()
        if Restaurant.objects.filter(slug=slug).exists():
            return Response(
                {"detail": f"Slug '{slug}' already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        owner_email = data["owner_email"].lower().strip()
        if User.objects.filter(email__iexact=owner_email).exists():
            return Response(
                {"detail": "Owner email already registered."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        restaurant = Restaurant.objects.create(
            name=data["name"].strip(),
            slug=slug,
            phone=data.get("phone") or "",
            email=data.get("email") or "",
            address=data.get("address") or "",
            description=data.get("description") or "",
        )
        from apps.payments.models import get_payment_settings

        get_payment_settings(restaurant)

        owner = User.objects.create_user(
            email=owner_email,
            password=data["owner_password"],
            role=User.Role.ADMIN,
            is_staff=False,
            is_superuser=False,
        )
        full_name = (data.get("owner_full_name") or owner_email.split("@")[0]).strip()
        StaffProfile.objects.create(
            user=owner,
            full_name=full_name,
            staff_role=StaffProfile.StaffRole.ADMIN,
        )
        RestaurantMembership.objects.create(
            user=owner,
            restaurant=restaurant,
            role=RestaurantMembership.Role.OWNER,
            is_active=True,
        )

        log_platform_action(
            request=request,
            action=PlatformAuditLog.Action.RESTAURANT_CREATED,
            summary=f"Created restaurant '{restaurant.name}' with owner {owner.email}",
            restaurant=restaurant,
            metadata={"owner_email": owner.email, "slug": restaurant.slug},
        )

        payload = _enrich_restaurant(restaurant)
        payload["owner"] = {"id": owner.id, "email": owner.email}
        return Response(payload, status=status.HTTP_201_CREATED)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        restaurant = get_object_or_404(Restaurant, pk=pk)
        ser = PlatformRestaurantUpdateSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        if not data:
            return Response(
                {"detail": "No fields to update."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        changed = {}
        for field, value in data.items():
            old = getattr(restaurant, field)
            if old != value:
                setattr(restaurant, field, value)
                changed[field] = {"from": str(old), "to": str(value)}
        if changed:
            restaurant.save()
            log_platform_action(
                request=request,
                action=PlatformAuditLog.Action.RESTAURANT_UPDATED,
                summary=f"Updated restaurant '{restaurant.name}' ({', '.join(changed)})",
                restaurant=restaurant,
                metadata={"changed": changed},
            )
        return Response(_enrich_restaurant(restaurant))

    @action(detail=True, methods=["post"], url_path="disable")
    @transaction.atomic
    def disable(self, request, pk=None):
        restaurant = get_object_or_404(Restaurant, pk=pk)
        restaurant.is_active = False
        restaurant.is_accepting_orders = False
        restaurant.save(update_fields=["is_active", "is_accepting_orders", "updated_at"])
        log_platform_action(
            request=request,
            action=PlatformAuditLog.Action.RESTAURANT_DISABLED,
            summary=f"Disabled restaurant '{restaurant.name}'",
            restaurant=restaurant,
        )
        return Response(_enrich_restaurant(restaurant))

    @action(detail=True, methods=["post"], url_path="enable")
    @transaction.atomic
    def enable(self, request, pk=None):
        restaurant = get_object_or_404(Restaurant, pk=pk)
        restaurant.is_active = True
        restaurant.save(update_fields=["is_active", "updated_at"])
        log_platform_action(
            request=request,
            action=PlatformAuditLog.Action.RESTAURANT_ENABLED,
            summary=f"Enabled restaurant '{restaurant.name}'",
            restaurant=restaurant,
        )
        return Response(_enrich_restaurant(restaurant))

    @action(detail=True, methods=["post"], url_path="pause-orders")
    @transaction.atomic
    def pause_orders(self, request, pk=None):
        restaurant = get_object_or_404(Restaurant, pk=pk)
        restaurant.is_accepting_orders = False
        restaurant.save(update_fields=["is_accepting_orders", "updated_at"])
        log_platform_action(
            request=request,
            action=PlatformAuditLog.Action.ORDERS_PAUSED,
            summary=f"Paused orders for '{restaurant.name}'",
            restaurant=restaurant,
        )
        return Response(_enrich_restaurant(restaurant))

    @action(detail=True, methods=["post"], url_path="resume-orders")
    @transaction.atomic
    def resume_orders(self, request, pk=None):
        restaurant = get_object_or_404(Restaurant, pk=pk)
        if not restaurant.is_active:
            return Response(
                {"detail": "Enable the restaurant before resuming orders."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        restaurant.is_accepting_orders = True
        restaurant.save(update_fields=["is_accepting_orders", "updated_at"])
        log_platform_action(
            request=request,
            action=PlatformAuditLog.Action.ORDERS_RESUMED,
            summary=f"Resumed orders for '{restaurant.name}'",
            restaurant=restaurant,
        )
        return Response(_enrich_restaurant(restaurant))

    @action(detail=True, methods=["get", "patch"], url_path="payment-settings")
    @transaction.atomic
    def payment_settings(self, request, pk=None):
        """Platform admin: view/update JazzCash / EasyPaisa for a tenant."""
        from apps.payments.models import get_payment_settings
        from apps.payments.settings_serializers import (
            RestaurantPaymentSettingsSerializer,
            RestaurantPaymentSettingsUpdateSerializer,
        )

        restaurant = get_object_or_404(Restaurant, pk=pk)
        pay = get_payment_settings(restaurant)
        if request.method == "GET":
            return Response(RestaurantPaymentSettingsSerializer(pay).data)

        ser = RestaurantPaymentSettingsUpdateSerializer(
            data=request.data, partial=True
        )
        ser.is_valid(raise_exception=True)
        pay = ser.apply(pay)
        log_platform_action(
            request=request,
            action=PlatformAuditLog.Action.RESTAURANT_UPDATED,
            summary=f"Updated payment settings for '{restaurant.name}'",
            restaurant=restaurant,
            metadata={
                "jazzcash_enabled": pay.jazzcash_enabled,
                "easypaisa_enabled": pay.easypaisa_enabled,
                "jazzcash_configured": pay.jazzcash_configured,
                "easypaisa_configured": pay.easypaisa_configured,
            },
        )
        return Response(RestaurantPaymentSettingsSerializer(pay).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="logo",
        parser_classes=[MultiPartParser, FormParser, JSONParser],
    )
    @transaction.atomic
    def logo(self, request, pk=None):
        """Upload restaurant logo (used in ops UI + guest app branding)."""
        restaurant = get_object_or_404(Restaurant, pk=pk)
        upload = request.FILES.get("file") or request.FILES.get("logo")
        logo_url = (request.data.get("logo_url") or "").strip()

        if upload is not None:
            content_type = (upload.content_type or "").lower()
            allowed = {
                "image/jpeg",
                "image/png",
                "image/webp",
                "image/gif",
            }
            if content_type not in allowed:
                return Response(
                    {"detail": "Only JPEG, PNG, WebP, or GIF images are allowed."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if upload.size and upload.size > 8 * 1024 * 1024:
                return Response(
                    {"detail": "Image must be 8 MB or smaller."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            safe_name = get_valid_filename(upload.name) or "logo.jpg"
            storage_path = (
                f"logos/{restaurant.slug}/{uuid_mod.uuid4().hex}_{safe_name}"
            )
            saved = default_storage.save(storage_path, upload)
            url = default_storage.url(saved)
            if url.startswith("/"):
                public_base = (getattr(settings, "PUBLIC_BASE_URL", None) or "").rstrip(
                    "/"
                )
                if public_base:
                    url = f"{public_base}{url}"
                else:
                    url = request.build_absolute_uri(url)
            restaurant.logo_url = url
        elif logo_url:
            restaurant.logo_url = logo_url
        else:
            return Response(
                {"detail": "Provide a logo file or logo_url."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        restaurant.save(update_fields=["logo_url"])
        log_platform_action(
            request=request,
            action=PlatformAuditLog.Action.RESTAURANT_UPDATED,
            summary=f"Updated logo for '{restaurant.name}'",
            restaurant=restaurant,
            metadata={"logo_url": restaurant.logo_url},
        )
        return Response(_enrich_restaurant(restaurant))

    def _android_apk_after_save(self, request, restaurant, before, result):
        restaurant.refresh_from_db()
        changed = {
            k: {"from": before[k], "to": getattr(restaurant, k)}
            for k in before
            if before[k] != getattr(restaurant, k)
        }
        if changed:
            log_platform_action(
                request=request,
                action=PlatformAuditLog.Action.RESTAURANT_UPDATED,
                summary=f"Updated Android APK for '{restaurant.name}'",
                restaurant=restaurant,
                metadata={
                    "changed": changed,
                    "apk_meta": (result.data or {}).get("apk_meta")
                    if hasattr(result, "data")
                    else None,
                },
            )
        payload = _enrich_restaurant(restaurant)
        if hasattr(result, "data") and isinstance(result.data, dict):
            payload["apk_meta_parsed"] = bool(result.data.get("apk_meta_parsed"))
            payload["apk_meta"] = result.data.get("apk_meta") or {}
        return Response(payload)

    @action(
        detail=True,
        methods=["post"],
        url_path="android-apk",
        parser_classes=[MultiPartParser, FormParser, JSONParser],
    )
    @transaction.atomic
    def android_apk(self, request, pk=None):
        """Upload APK or set download URL / version / package for a tenant."""
        restaurant = get_object_or_404(Restaurant, pk=pk)
        upload = request.FILES.get("file") or request.FILES.get("apk")
        apk_url = request.data.get("apk_url")
        if apk_url is None:
            apk_url = request.data.get("android_apk_url")
        version = request.data.get("version")
        if version is None:
            version = request.data.get("android_app_version")
        package_name = request.data.get("package_name")
        if package_name is None:
            package_name = request.data.get("android_package_name")

        before = {
            "android_apk_url": restaurant.android_apk_url,
            "android_app_version": restaurant.android_app_version,
            "android_package_name": restaurant.android_package_name,
        }
        result = save_android_apk(
            request,
            restaurant,
            upload=upload,
            apk_url=apk_url if upload is None else None,
            version=version,
            package_name=package_name,
        )
        if result.status_code >= 400:
            return result
        return self._android_apk_after_save(request, restaurant, before, result)

    @action(
        detail=True,
        methods=["post"],
        url_path="android-apk-chunk",
        parser_classes=[MultiPartParser, FormParser],
    )
    def android_apk_chunk(self, request, pk=None):
        """
        Accept one APK chunk (≤3MB). Used for large builds that exceed the
        Vercel admin proxy body limit. Finalize with android-apk-complete/.
        """
        restaurant = get_object_or_404(Restaurant, pk=pk)
        upload_id = (request.data.get("upload_id") or "").strip()
        chunk_file = request.FILES.get("chunk") or request.FILES.get("file")
        if not chunk_file:
            return Response(
                {"detail": "Missing chunk file."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            chunk_index = int(request.data.get("chunk_index"))
            total_chunks = int(request.data.get("total_chunks"))
            total_size = int(request.data.get("total_size"))
            progress = save_apk_chunk(
                restaurant_id=restaurant.id,
                upload_id=upload_id,
                chunk_index=chunk_index,
                total_chunks=total_chunks,
                total_size=total_size,
                filename=(request.data.get("filename") or chunk_file.name or "app.apk"),
                chunk_file=chunk_file,
            )
        except (TypeError, ValueError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(progress)

    @action(
        detail=True,
        methods=["post"],
        url_path="android-apk-complete",
        parser_classes=[JSONParser, FormParser, MultiPartParser],
    )
    @transaction.atomic
    def android_apk_complete(self, request, pk=None):
        """Assemble previously uploaded chunks and publish the APK URL."""
        restaurant = get_object_or_404(Restaurant, pk=pk)
        upload_id = (request.data.get("upload_id") or "").strip()
        if not upload_id:
            return Response(
                {"detail": "upload_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        version = request.data.get("version")
        if version is None:
            version = request.data.get("android_app_version")
        package_name = request.data.get("package_name")
        if package_name is None:
            package_name = request.data.get("android_package_name")

        before = {
            "android_apk_url": restaurant.android_apk_url,
            "android_app_version": restaurant.android_app_version,
            "android_package_name": restaurant.android_package_name,
        }
        assembled_path = None
        try:
            assembled_path, filename, total_size = assemble_apk_chunks_to_path(
                restaurant_id=restaurant.id,
                upload_id=upload_id,
            )
            with open(assembled_path, "rb") as fh:
                upload = _DiskUpload(fh, name=filename, size=total_size)
                result = save_android_apk(
                    request,
                    restaurant,
                    upload=upload,
                    version=version,
                    package_name=package_name,
                    disk_path=str(assembled_path),
                )
        except FileNotFoundError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except ValueError as exc:
            cleanup_apk_chunks(restaurant.id, upload_id)
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            cleanup_apk_chunks(restaurant.id, upload_id)
            return Response(
                {"detail": f"Failed to finalize APK: {exc}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        finally:
            cleanup_apk_chunks(restaurant.id, upload_id)

        if result.status_code >= 400:
            return result
        return self._android_apk_after_save(request, restaurant, before, result)

    @action(detail=True, methods=["post"], url_path="owners")
    @transaction.atomic
    def owners(self, request, pk=None):
        """Attach or replace the owner for a restaurant."""
        restaurant = get_object_or_404(Restaurant, pk=pk)
        ser = PlatformOwnerSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        owner_email = data["owner_email"].lower().strip()

        user = User.objects.filter(email__iexact=owner_email).first()
        password_reset = False
        if user is None:
            password = data.get("owner_password")
            if not password:
                return Response(
                    {"detail": "owner_password required when creating a new user."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user = User.objects.create_user(
                email=owner_email,
                password=password,
                role=User.Role.ADMIN,
                is_staff=False,
                is_superuser=False,
            )
            StaffProfile.objects.create(
                user=user,
                full_name=(data.get("owner_full_name") or owner_email.split("@")[0]),
                staff_role=StaffProfile.StaffRole.ADMIN,
            )
        else:
            if user.role == User.Role.PLATFORM_ADMIN:
                return Response(
                    {"detail": "Cannot assign platform admin as restaurant owner."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if data.get("owner_password"):
                user.set_password(data["owner_password"])
                password_reset = True
            user.role = User.Role.ADMIN
            user.is_superuser = False
            user.save()

        # Users directory / Owner Access card read StaffProfile.full_name.
        existing_staff = StaffProfile.objects.filter(user=user).first()
        display_name = (data.get("owner_full_name") or "").strip()
        if len(display_name) < 2:
            return Response(
                {"detail": "owner_full_name is required (at least 2 characters)."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        StaffProfile.objects.update_or_create(
            user=user,
            defaults={
                "full_name": display_name,
                "staff_role": (
                    existing_staff.staff_role
                    if existing_staff
                    else StaffProfile.StaffRole.ADMIN
                ),
            },
        )
        # Drop cached reverse relation so a follow-up GET sees the new name.
        if hasattr(user, "_state"):
            user.__dict__.pop("staff_profile", None)

        if data.get("replace_existing"):
            RestaurantMembership.objects.filter(
                restaurant=restaurant,
                role=RestaurantMembership.Role.OWNER,
            ).exclude(user=user).update(role=RestaurantMembership.Role.ADMIN)

        membership, _ = RestaurantMembership.objects.update_or_create(
            user=user,
            restaurant=restaurant,
            defaults={
                "role": RestaurantMembership.Role.OWNER,
                "is_active": True,
            },
        )
        log_platform_action(
            request=request,
            action=(
                PlatformAuditLog.Action.OWNER_PASSWORD_RESET
                if password_reset
                else PlatformAuditLog.Action.OWNER_ASSIGNED
            ),
            summary=f"Assigned owner {user.email} to '{restaurant.name}'",
            restaurant=restaurant,
            metadata={
                "owner_email": user.email,
                "owner_full_name": display_name,
                "password_reset": password_reset,
            },
        )
        return Response(
            {
                "restaurant_id": restaurant.id,
                "owner": {
                    "id": user.id,
                    "email": user.email,
                    "full_name": display_name,
                },
                "membership_role": membership.role,
            }
        )


class PlatformOverviewView(APIView):
    """Ops snapshot for the platform console home."""

    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        now = timezone.now()
        day_ago = now - timedelta(hours=24)
        week_ago = now - timedelta(days=7)

        restaurants = Restaurant.objects.all()
        total = restaurants.count()
        active = restaurants.filter(is_active=True).count()
        disabled = restaurants.filter(is_active=False).count()
        paused = restaurants.filter(is_active=True, is_accepting_orders=False).count()

        orders_24h = Order.objects.filter(placed_at__gte=day_ago)
        revenue_24h = (
            orders_24h.filter(status=Order.Status.DELIVERED).aggregate(s=Sum("total"))[
                "s"
            ]
            or 0
        )
        active_orders = Order.objects.filter(
            status__in=[
                Order.Status.PENDING,
                Order.Status.CONFIRMED,
                Order.Status.PREPARING,
                Order.Status.READY,
                Order.Status.OUT_FOR_DELIVERY,
            ]
        ).count()

        top = list(
            Restaurant.objects.annotate(
                order_count=Count(
                    "orders",
                    filter=Q(orders__placed_at__gte=week_ago),
                )
            )
            .order_by("-order_count")[:5]
            .values("id", "name", "slug", "is_active", "is_accepting_orders", "order_count")
        )

        attention = list(
            restaurants.filter(
                Q(is_active=False) | Q(is_accepting_orders=False)
            ).values("id", "name", "slug", "is_active", "is_accepting_orders")[:10]
        )

        recent_audit = [
            {
                "id": row.id,
                "action": row.action,
                "summary": row.summary,
                "restaurant_id": row.restaurant_id,
                "restaurant_name": row.restaurant.name if row.restaurant else None,
                "actor_email": row.actor.email if row.actor else None,
                "created_at": row.created_at.isoformat(),
            }
            for row in PlatformAuditLog.objects.select_related(
                "actor", "restaurant"
            )[:12]
        ]

        staff_memberships = RestaurantMembership.objects.filter(
            is_active=True,
            role__in=[
                RestaurantMembership.Role.OWNER,
                RestaurantMembership.Role.ADMIN,
                RestaurantMembership.Role.KITCHEN,
                RestaurantMembership.Role.DELIVERY,
            ],
        ).count()
        customers = RestaurantMembership.objects.filter(
            is_active=True,
            role=RestaurantMembership.Role.CUSTOMER,
        ).count()
        platform_admins = User.objects.filter(
            role=User.Role.PLATFORM_ADMIN
        ).count()

        healthy = restaurants.filter(
            is_active=True, is_accepting_orders=True
        ).count()
        health_score = int(round((healthy / total) * 100)) if total else 100

        return Response(
            {
                "generated_at": now.isoformat(),
                "restaurants": {
                    "total": total,
                    "active": active,
                    "disabled": disabled,
                    "paused": paused,
                    "healthy": healthy,
                    "health_score": health_score,
                },
                "orders": {
                    "active": active_orders,
                    "last_24h": orders_24h.count(),
                    "revenue_24h": float(revenue_24h),
                },
                "users": {
                    "platform_admins": platform_admins,
                    "staff_memberships": staff_memberships,
                    "customers": customers,
                    "total": staff_memberships + customers + platform_admins,
                },
                "glossary": {
                    "pause": "Stops new customer orders. Staff can still log in and finish kitchen work.",
                    "disable": "Turns the tenant off. Staff should not operate; treat as suspended.",
                },
                "top_restaurants_7d": top,
                "needs_attention": attention,
                "recent_audit": recent_audit,
            }
        )


class PlatformAuditListView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = PlatformAuditLog.objects.select_related("actor", "restaurant")
        action = request.query_params.get("action")
        restaurant_id = request.query_params.get("restaurant")
        if action:
            qs = qs.filter(action=action)
        if restaurant_id:
            qs = qs.filter(restaurant_id=restaurant_id)
        limit = min(int(request.query_params.get("limit") or 100), 500)
        rows = qs[:limit]
        return Response(
            {
                "count": qs.count(),
                "results": [
                    {
                        "id": row.id,
                        "action": row.action,
                        "action_display": row.get_action_display(),
                        "summary": row.summary,
                        "metadata": row.metadata,
                        "ip_address": row.ip_address,
                        "restaurant_id": row.restaurant_id,
                        "restaurant_name": row.restaurant.name if row.restaurant else None,
                        "actor_email": row.actor.email if row.actor else None,
                        "created_at": row.created_at.isoformat(),
                    }
                    for row in rows
                ],
            }
        )


class PlatformHealthView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        return Response(
            {
                "role": "platform_admin",
                "restaurants": Restaurant.objects.count(),
                "audit_events": PlatformAuditLog.objects.count(),
            }
        )

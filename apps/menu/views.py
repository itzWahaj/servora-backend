import uuid

from django.conf import settings
from django.contrib.postgres.search import TrigramSimilarity
from django.core.files.storage import default_storage
from django.utils.text import get_valid_filename
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action, api_view, parser_classes, permission_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.accounts.permissions import IsAdminOrReadOnly, IsStaffOrAdmin
from apps.accounts.tenancy import KANBAN_ROLES, OPS_ROLES, resolve_restaurant
from apps.restaurant.models import Restaurant

from .catalog import build_catalog_response, sync_catalog
from .models import Category, MenuItem, ItemModifier
from .serializers import (
    CategorySerializer,
    CategoryWithItemsSerializer,
    MenuItemSerializer,
    MenuItemListSerializer,
    MenuItemCreateUpdateSerializer,
    ItemModifierSerializer,
)
from .filters import MenuItemFilter

ALLOWED_IMAGE_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
}
MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # 8 MB


@api_view(["POST"])
@parser_classes([MultiPartParser, FormParser])
@permission_classes([IsStaffOrAdmin])
def upload_menu_image(request):
    """
    Upload a menu/category image.
    Returns { url } suitable for image_url fields.
    """
    upload = request.FILES.get("file") or request.FILES.get("image")
    if not upload:
        return Response({"detail": "No image file provided."}, status=status.HTTP_400_BAD_REQUEST)

    content_type = (upload.content_type or "").lower()
    if content_type not in ALLOWED_IMAGE_TYPES:
        return Response(
            {"detail": "Only JPEG, PNG, WebP, or GIF images are allowed."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if upload.size and upload.size > MAX_UPLOAD_BYTES:
        return Response(
            {"detail": "Image must be 8 MB or smaller."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    folder = (request.data.get("folder") or "menu").strip().replace("..", "")
    folder = folder.strip("/") or "menu"
    safe_name = get_valid_filename(upload.name) or "image.jpg"
    storage_path = f"{folder}/{uuid.uuid4().hex}_{safe_name}"
    saved = default_storage.save(storage_path, upload)
    url = default_storage.url(saved)

    if url.startswith("/"):
        public = (getattr(settings, "PUBLIC_BASE_URL", None) or "").rstrip("/")
        if public:
            url = f"{public}{url}"
        else:
            url = request.build_absolute_uri(url)

    return Response({"url": url, "path": saved}, status=status.HTTP_201_CREATED)


def _dev_or_admin_readonly():
    if settings.DEBUG:
        return [permissions.AllowAny()]
    return [IsAdminOrReadOnly()]


def _resolve_public_or_staff_restaurant(request):
    """
    Reads: any client may load a restaurant catalog via ?restaurant= / header.
    Writes: must use an ops membership for that restaurant (handled by callers).
    """
    rid = request.query_params.get("restaurant") or request.query_params.get(
        "restaurant_id"
    )
    header = request.headers.get("X-Restaurant-Id")
    raw = rid or header
    if raw:
        try:
            return Restaurant.objects.get(pk=int(raw), is_active=True)
        except (Restaurant.DoesNotExist, TypeError, ValueError):
            raise NotFound("Restaurant not found.")

    if request.user.is_authenticated:
        from apps.accounts.tenancy import active_memberships

        if active_memberships(request.user).filter(role__in=OPS_ROLES).exists():
            restaurant, _ = resolve_restaurant(request, required_roles=OPS_ROLES)
            return restaurant

    raise ValidationError(
        {"detail": "restaurant id is required (query ?restaurant= or X-Restaurant-Id)."}
    )


class CategoryViewSet(viewsets.ModelViewSet):
    """CRUD for menu categories — scoped per restaurant."""

    lookup_field = "slug"
    filterset_fields = ["restaurant", "is_active"]

    def get_permissions(self):
        return _dev_or_admin_readonly()

    def get_queryset(self):
        qs = Category.objects.all()
        rid = self.request.query_params.get("restaurant")
        header = self.request.headers.get("X-Restaurant-Id")
        raw = rid or header
        if raw:
            try:
                qs = qs.filter(restaurant_id=int(raw))
            except (TypeError, ValueError):
                qs = qs.none()
        elif self.request.user.is_authenticated:
            from apps.accounts.tenancy import active_memberships

            if active_memberships(self.request.user).filter(role__in=OPS_ROLES).exists():
                restaurant, _ = resolve_restaurant(
                    self.request, required_roles=OPS_ROLES
                )
                qs = qs.filter(restaurant=restaurant)
        return qs

    def get_serializer_class(self):
        if self.action == "retrieve":
            return CategoryWithItemsSerializer
        return CategorySerializer

    def perform_create(self, serializer):
        restaurant, _ = resolve_restaurant(self.request, required_roles=OPS_ROLES)
        serializer.save(restaurant=restaurant)

    @action(detail=False, methods=["get", "put"], url_path="catalog")
    def catalog(self, request):
        """
        Flat catalog for admin + mobile:
        GET  → { categories, menuItems, updatedAt }
        PUT  → replace full menu for the active restaurant
        """
        if request.method == "PUT":
            restaurant, _ = resolve_restaurant(request, required_roles=OPS_ROLES)
            body = request.data or {}
            categories = body.get("categories")
            menu_items = body.get("menuItems")
            if not isinstance(categories, list) or not isinstance(menu_items, list):
                return Response(
                    {"error": "categories and menuItems arrays are required"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            catalog = sync_catalog(categories, menu_items, restaurant=restaurant)
            return Response(catalog)

        restaurant = _resolve_public_or_staff_restaurant(request)
        include_unavailable = request.query_params.get("all") == "1"
        if include_unavailable or (
            settings.DEBUG
            and request.user.is_authenticated
            and active_ops(request)
        ):
            include_unavailable = True

        return Response(
            build_catalog_response(
                restaurant,
                include_unavailable=include_unavailable,
                request=request,
            )
        )

    @action(detail=False, methods=["get"])
    def full_menu(self, request):
        """Return active categories with items for one restaurant."""
        restaurant = _resolve_public_or_staff_restaurant(request)
        categories = (
            Category.objects.filter(is_active=True, restaurant=restaurant)
            .prefetch_related("items__modifiers")
        )
        serializer = CategoryWithItemsSerializer(
            categories, many=True, context={"request": request}
        )
        return Response(serializer.data)


def active_ops(request) -> bool:
    from apps.accounts.tenancy import active_memberships

    return active_memberships(request.user).filter(role__in=OPS_ROLES).exists()


class MenuItemViewSet(viewsets.ModelViewSet):
    """CRUD for menu items with fuzzy search via pg_trgm."""

    filterset_class = MenuItemFilter
    search_fields = ["name", "description"]
    ordering_fields = ["price", "sort_order", "created_at", "name"]
    lookup_value_regex = r"\d+"

    def get_permissions(self):
        return _dev_or_admin_readonly()

    def _restaurant_id_filter(self):
        rid = self.request.query_params.get("restaurant")
        header = self.request.headers.get("X-Restaurant-Id")
        raw = rid or header
        if raw:
            try:
                return int(raw)
            except (TypeError, ValueError):
                return None
        if self.request.user.is_authenticated and active_ops(self.request):
            restaurant, _ = resolve_restaurant(self.request, required_roles=OPS_ROLES)
            return restaurant.id
        return None

    def get_queryset(self):
        qs = MenuItem.objects.select_related("category").prefetch_related(
            "modifiers", "images"
        )
        restaurant_id = self._restaurant_id_filter()
        if restaurant_id is not None:
            qs = qs.filter(category__restaurant_id=restaurant_id)
        elif self.action in ("list", "search"):
            # Refuse unscoped lists in production multi-tenant mode
            if not settings.DEBUG:
                qs = qs.none()

        if settings.DEBUG:
            return qs
        if not (
            self.request.user.is_authenticated and active_ops(self.request)
        ):
            qs = qs.filter(is_available=True, category__is_active=True)
        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return MenuItemListSerializer
        if self.action in ("create", "update", "partial_update"):
            return MenuItemCreateUpdateSerializer
        return MenuItemSerializer

    @action(detail=False, methods=["get"])
    def search(self, request):
        """Fuzzy search using PostgreSQL pg_trgm trigram similarity."""
        query = request.query_params.get("q", "").strip()
        if not query or len(query) < 2:
            return Response([])

        restaurant_id = self._restaurant_id_filter()
        if restaurant_id is None and not settings.DEBUG:
            return Response(
                {"detail": "restaurant id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        results = MenuItem.objects.filter(
            is_available=True, category__is_active=True
        )
        if restaurant_id is not None:
            results = results.filter(category__restaurant_id=restaurant_id)
        results = (
            results.annotate(similarity=TrigramSimilarity("name", query))
            .filter(similarity__gt=0.1)
            .order_by("-similarity")[:20]
        )
        serializer = MenuItemListSerializer(
            results, many=True, context={"request": request}
        )
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def toggle_availability(self, request, pk=None):
        """Quick 86 / restock — owner/admin/kitchen (and other kanban staff)."""
        resolve_restaurant(request, required_roles=KANBAN_ROLES)
        item = self.get_object()
        item.is_available = not item.is_available
        item.save(update_fields=["is_available"])
        return Response({"is_available": item.is_available})


class ItemModifierViewSet(viewsets.ModelViewSet):
    """CRUD for item modifiers."""

    serializer_class = ItemModifierSerializer

    def get_permissions(self):
        return _dev_or_admin_readonly()

    def get_queryset(self):
        return ItemModifier.objects.filter(menu_item_id=self.kwargs.get("item_pk"))

    def perform_create(self, serializer):
        resolve_restaurant(self.request, required_roles=OPS_ROLES)
        serializer.save(menu_item_id=self.kwargs.get("item_pk"))

import uuid

from django.conf import settings
from django.contrib.postgres.search import TrigramSimilarity
from django.core.files.storage import default_storage
from django.utils.text import get_valid_filename
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action, api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.restaurant.views import IsAdminOrReadOnly
from .catalog import build_catalog_response, get_or_create_restaurant, sync_catalog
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


class IsStaffOrAdmin(permissions.BasePermission):
    """Staff console users may upload media."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
            return True
        return getattr(user, "role", None) in ("admin", "staff")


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
        # Prefer public VPS URL when behind the Vercel proxy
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


class CategoryViewSet(viewsets.ModelViewSet):
    """CRUD for menu categories."""

    queryset = Category.objects.all()
    lookup_field = "slug"
    filterset_fields = ["restaurant", "is_active"]

    def get_permissions(self):
        return _dev_or_admin_readonly()

    def get_serializer_class(self):
        if self.action == "retrieve":
            return CategoryWithItemsSerializer
        return CategorySerializer

    @action(detail=False, methods=["get", "put"], url_path="catalog")
    def catalog(self, request):
        """
        Flat catalog for admin + mobile:
        GET  → { categories, menuItems, updatedAt }
        PUT  → replace full menu from same shape
        """
        restaurant = get_or_create_restaurant()

        if request.method == "PUT":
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

        include_unavailable = request.query_params.get("all") == "1"
        # Admin always wants the full set; mobile passes nothing → available only
        # but for simplicity both can use all=1. Default: include unavailable in DEBUG.
        if include_unavailable or settings.DEBUG:
            include_unavailable = True

        restaurant_id = request.query_params.get("restaurant")
        target = restaurant
        if restaurant_id:
            from apps.restaurant.models import Restaurant

            target = Restaurant.objects.filter(pk=restaurant_id).first() or restaurant

        return Response(
            build_catalog_response(
                target,
                include_unavailable=include_unavailable,
                request=request,
            )
        )

    @action(detail=False, methods=["get"])
    def full_menu(self, request):
        """Return all active categories with their items — nested format."""
        restaurant_id = request.query_params.get("restaurant")
        categories = Category.objects.filter(is_active=True)
        if restaurant_id:
            categories = categories.filter(restaurant_id=restaurant_id)
        categories = categories.prefetch_related("items__modifiers")
        serializer = CategoryWithItemsSerializer(
            categories, many=True, context={"request": request}
        )
        return Response(serializer.data)


class MenuItemViewSet(viewsets.ModelViewSet):
    """CRUD for menu items with fuzzy search via pg_trgm."""

    filterset_class = MenuItemFilter
    search_fields = ["name", "description"]
    ordering_fields = ["price", "sort_order", "created_at", "name"]
    lookup_value_regex = r"\d+"

    def get_permissions(self):
        return _dev_or_admin_readonly()

    def get_queryset(self):
        qs = MenuItem.objects.select_related("category").prefetch_related(
            "modifiers", "images"
        )
        if settings.DEBUG:
            return qs
        if not (
            self.request.user.is_authenticated
            and getattr(self.request.user, "role", None) == "admin"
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

        results = (
            MenuItem.objects.filter(is_available=True, category__is_active=True)
            .annotate(similarity=TrigramSimilarity("name", query))
            .filter(similarity__gt=0.1)
            .order_by("-similarity")[:20]
        )
        serializer = MenuItemListSerializer(
            results, many=True, context={"request": request}
        )
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def toggle_availability(self, request, pk=None):
        """Quick toggle for item availability (admin)."""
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
        serializer.save(menu_item_id=self.kwargs.get("item_pk"))

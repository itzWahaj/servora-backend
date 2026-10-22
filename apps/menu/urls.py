from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_nested import routers as nested_routers

from .views import (
    CategoryViewSet,
    MenuItemViewSet,
    ItemModifierViewSet,
    upload_menu_image,
)

router = DefaultRouter()
router.register(r"categories", CategoryViewSet, basename="category")
router.register(r"items", MenuItemViewSet, basename="menuitem")

# Nested route: /api/menu/items/{item_pk}/modifiers/
items_router = nested_routers.NestedDefaultRouter(router, r"items", lookup="item")
items_router.register(r"modifiers", ItemModifierViewSet, basename="item-modifiers")

urlpatterns = [
    path("upload/", upload_menu_image, name="menu-upload"),
    path("", include(router.urls)),
    path("", include(items_router.urls)),
]

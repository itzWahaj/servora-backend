import django_filters

from .models import MenuItem


class MenuItemFilter(django_filters.FilterSet):
    """Filter menu items by category, availability, price range, and tags."""

    category = django_filters.NumberFilter(field_name="category__id")
    category_slug = django_filters.CharFilter(field_name="category__slug")
    min_price = django_filters.NumberFilter(field_name="price", lookup_expr="gte")
    max_price = django_filters.NumberFilter(field_name="price", lookup_expr="lte")
    is_featured = django_filters.BooleanFilter()
    is_available = django_filters.BooleanFilter()
    tag = django_filters.CharFilter(method="filter_by_tag")

    class Meta:
        model = MenuItem
        fields = ["category", "category_slug", "is_featured", "is_available"]

    def filter_by_tag(self, queryset, name, value):
        """Filter items that contain the given tag in their JSON tags array."""
        return queryset.filter(tags__contains=[value])

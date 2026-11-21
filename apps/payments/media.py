"""Helpers for payment proof media URLs."""

from django.conf import settings


def absolute_file_url(file_field, request=None) -> str | None:
    if not file_field:
        return None
    try:
        url = file_field.url
    except ValueError:
        return None
    if not url:
        return None
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if url.startswith("/"):
        public = (getattr(settings, "PUBLIC_BASE_URL", None) or "").rstrip("/")
        if public:
            return f"{public}{url}"
        if request is not None:
            return request.build_absolute_uri(url)
    return url


ALLOWED_PROOF_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_PROOF_BYTES = 8 * 1024 * 1024  # 8 MB

"""Shared helpers for per-tenant Android APK upload / URL management."""

from __future__ import annotations

import logging
import tempfile
import uuid

from django.conf import settings
from django.core.files.storage import default_storage
from django.utils.text import get_valid_filename
from rest_framework import status
from rest_framework.response import Response

from .models import Restaurant

logger = logging.getLogger(__name__)

MAX_APK_BYTES = 150 * 1024 * 1024  # 150 MB
ALLOWED_APK_TYPES = {
    "application/vnd.android.package-archive",
    "application/octet-stream",
    "application/java-archive",
    "application/zip",
}


def absolute_media_url(request, url: str) -> str:
    if url.startswith("/"):
        public = (getattr(settings, "PUBLIC_BASE_URL", None) or "").rstrip("/")
        if public:
            return f"{public}{url}"
        return request.build_absolute_uri(url)
    return url


def _rewind(upload) -> None:
    try:
        upload.seek(0)
    except Exception:
        pass


def extract_apk_metadata(upload) -> dict[str, str]:
    """
    Read package name + versionName from an uploaded APK (AndroidManifest).
    Returns {} if parsing fails or pyaxmlparser is unavailable.
    """
    try:
        from pyaxmlparser import APK
    except ImportError:
        logger.warning("pyaxmlparser not installed — APK autofill skipped")
        return {}

    _rewind(upload)
    try:
        with tempfile.NamedTemporaryFile(suffix=".apk", delete=True) as tmp:
            for chunk in upload.chunks():
                tmp.write(chunk)
            tmp.flush()
            apk = APK(tmp.name)
            package = (getattr(apk, "package", None) or "").strip()
            version = (getattr(apk, "version_name", None) or "").strip()
            # Some builds expose version via get_androidversion_name()
            if not version and hasattr(apk, "get_androidversion_name"):
                try:
                    version = (apk.get_androidversion_name() or "").strip()
                except Exception:
                    pass
            meta: dict[str, str] = {}
            if package:
                meta["package_name"] = package[:200]
            if version:
                meta["version"] = version[:32]
            return meta
    except Exception:
        logger.exception("Failed to parse APK metadata for autofill")
        return {}
    finally:
        _rewind(upload)


def save_android_apk(
    request,
    restaurant: Restaurant,
    *,
    upload=None,
    apk_url: str | None = None,
    version: str | None = None,
    package_name: str | None = None,
) -> Response:
    """
    Accept either a multipart APK file or an external URL (Play / CDN).
    On file upload, version + package are auto-filled from the APK when possible.
    Explicit form values still win over parsed metadata.
    """
    update_fields: list[str] = []
    parsed: dict[str, str] = {}

    if upload is not None:
        name = (getattr(upload, "name", "") or "").lower()
        content_type = (getattr(upload, "content_type", None) or "").lower()
        if not name.endswith(".apk") and content_type not in ALLOWED_APK_TYPES:
            return Response(
                {"detail": "Upload a .apk file (Android package)."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if upload.size and upload.size > MAX_APK_BYTES:
            return Response(
                {"detail": "APK must be 150 MB or smaller."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        parsed = extract_apk_metadata(upload)

        # Form values override parse; parse fills blanks.
        form_version = (version or "").strip()
        form_package = (package_name or "").strip()
        resolved_version = form_version or parsed.get("version") or ""
        resolved_package = form_package or parsed.get("package_name") or ""

        safe_name = get_valid_filename(upload.name) or "app.apk"
        if not safe_name.lower().endswith(".apk"):
            safe_name = f"{safe_name}.apk"
        version_slug = (
            resolved_version or restaurant.android_app_version or "latest"
        ).strip()
        version_slug = get_valid_filename(version_slug) or "latest"
        storage_path = (
            f"apps/{restaurant.slug}/{version_slug}_{uuid.uuid4().hex[:8]}_{safe_name}"
        )
        _rewind(upload)
        saved = default_storage.save(storage_path, upload)
        url = absolute_media_url(request, default_storage.url(saved))
        restaurant.android_apk_url = url
        update_fields.append("android_apk_url")

        if resolved_version:
            restaurant.android_app_version = resolved_version[:32]
            update_fields.append("android_app_version")
        if resolved_package:
            restaurant.android_package_name = resolved_package[:200]
            update_fields.append("android_package_name")
    else:
        if apk_url is not None:
            restaurant.android_apk_url = apk_url.strip()
            update_fields.append("android_apk_url")
        if version is not None:
            restaurant.android_app_version = version.strip()[:32]
            update_fields.append("android_app_version")
        if package_name is not None:
            restaurant.android_package_name = package_name.strip()[:200]
            update_fields.append("android_package_name")

    if not update_fields:
        return Response(
            {
                "detail": "Provide a file upload, apk_url, android_app_version, "
                "and/or android_package_name."
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    restaurant.save(update_fields=list(dict.fromkeys(update_fields)))
    return Response(
        {
            "android_apk_url": restaurant.android_apk_url,
            "android_app_version": restaurant.android_app_version,
            "android_package_name": restaurant.android_package_name,
            "apk_meta_parsed": bool(parsed),
            "apk_meta": parsed,
        },
        status=status.HTTP_200_OK,
    )

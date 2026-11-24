"""Shared helpers for per-tenant Android APK upload / URL management."""

from __future__ import annotations

import logging
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.files.storage import default_storage
from django.utils.text import get_valid_filename
from rest_framework import status
from rest_framework.response import Response

from .models import Restaurant

logger = logging.getLogger(__name__)

MAX_APK_BYTES = 512 * 1024 * 1024  # 512 MB (chunked through admin proxy)
# Keep under Vercel ~4.5MB request body limit (with multipart overhead).
CHUNK_MAX_BYTES = 3 * 1024 * 1024
MAX_CHUNKS = 400  # ~512MB / 3MB with headroom
UPLOAD_ID_RE = re.compile(r"^[a-f0-9-]{36}$", re.I)
ALLOWED_APK_TYPES = {
    "application/vnd.android.package-archive",
    "application/octet-stream",
    "application/java-archive",
    "application/zip",
}


def _chunk_root() -> Path:
    root = Path(tempfile.gettempdir()) / "foodies_apk_chunks"
    root.mkdir(parents=True, exist_ok=True)
    return root


def chunk_session_dir(restaurant_id: int, upload_id: str) -> Path:
    if not UPLOAD_ID_RE.match(upload_id or ""):
        raise ValueError("Invalid upload_id")
    path = _chunk_root() / f"r{restaurant_id}" / upload_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_apk_chunk(
    *,
    restaurant_id: int,
    upload_id: str,
    chunk_index: int,
    total_chunks: int,
    total_size: int,
    filename: str,
    chunk_file,
) -> dict:
    """Persist one chunk; returns progress payload (does not finalize)."""
    if total_chunks < 1 or total_chunks > MAX_CHUNKS:
        raise ValueError("Invalid total_chunks")
    if chunk_index < 0 or chunk_index >= total_chunks:
        raise ValueError("Invalid chunk_index")
    if total_size < 1 or total_size > MAX_APK_BYTES:
        raise ValueError(
            f"APK must be {MAX_APK_BYTES // (1024 * 1024)} MB or smaller."
        )

    size = getattr(chunk_file, "size", None)
    if size is not None and size > CHUNK_MAX_BYTES + 64 * 1024:
        raise ValueError("Chunk too large")

    session = chunk_session_dir(restaurant_id, upload_id)
    meta_path = session / "meta.txt"
    if not meta_path.exists():
        safe = get_valid_filename(filename) or "app.apk"
        if not safe.lower().endswith(".apk"):
            safe = f"{safe}.apk"
        meta_path.write_text(
            f"{total_chunks}\n{total_size}\n{safe}\n", encoding="utf-8"
        )
    else:
        stored_total, stored_size, _ = meta_path.read_text(encoding="utf-8").split(
            "\n", 2
        )
        if int(stored_total) != total_chunks or int(stored_size) != total_size:
            raise ValueError("Chunk session metadata mismatch")

    part_path = session / f"part_{chunk_index:05d}"
    with open(part_path, "wb") as out:
        for block in chunk_file.chunks():
            out.write(block)

    received = sorted(session.glob("part_*"))
    return {
        "upload_id": upload_id,
        "chunk_index": chunk_index,
        "received_chunks": len(received),
        "total_chunks": total_chunks,
        "complete": len(received) >= total_chunks,
    }


def assemble_apk_chunks_to_path(
    *,
    restaurant_id: int,
    upload_id: str,
) -> tuple[Path, str, int]:
    """
    Concatenate chunk parts on disk.
    Returns (assembled_path, filename, total_size). Caller must cleanup session.
    """
    session = chunk_session_dir(restaurant_id, upload_id)
    meta_path = session / "meta.txt"
    if not meta_path.exists():
        raise FileNotFoundError("Upload session not found or expired")
    total_chunks_s, total_size_s, filename = meta_path.read_text(
        encoding="utf-8"
    ).split("\n", 2)
    total_chunks = int(total_chunks_s)
    total_size = int(total_size_s)
    filename = (filename or "app.apk").strip() or "app.apk"

    parts = [session / f"part_{i:05d}" for i in range(total_chunks)]
    missing = [p.name for p in parts if not p.exists()]
    if missing:
        raise FileNotFoundError(f"Missing chunks: {', '.join(missing[:5])}")

    assembled = session / "assembled.apk"
    written = 0
    with open(assembled, "wb") as out:
        for part in parts:
            with open(part, "rb") as inp:
                shutil.copyfileobj(inp, out, length=1024 * 1024)
            written += part.stat().st_size

    if written != total_size:
        raise ValueError(
            f"Assembled size {written} does not match declared {total_size}"
        )
    return assembled, filename, total_size


def cleanup_apk_chunks(restaurant_id: int, upload_id: str) -> None:
    try:
        session = _chunk_root() / f"r{restaurant_id}" / upload_id
        if session.exists():
            shutil.rmtree(session, ignore_errors=True)
    except Exception:
        logger.exception("Failed to cleanup APK chunk session %s", upload_id)


class _DiskUpload(File):
    """File wrapper with content_type for APK save helpers."""

    def __init__(self, file, name: str, size: int):
        super().__init__(file, name=name)
        self.size = size
        self.content_type = "application/vnd.android.package-archive"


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


def _meta_from_apk_path(path: str) -> dict[str, str]:
    from pyaxmlparser import APK

    apk = APK(path)
    package = (getattr(apk, "package", None) or "").strip()
    version = (getattr(apk, "version_name", None) or "").strip()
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


def extract_apk_metadata(upload, *, disk_path: str | None = None) -> dict[str, str]:
    """
    Read package name + versionName from an uploaded APK (AndroidManifest).
    Prefer disk_path when available (chunked assemble) to avoid a second full copy.
    Returns {} if parsing fails or pyaxmlparser is unavailable.
    """
    try:
        from pyaxmlparser import APK  # noqa: F401 — presence check
    except ImportError:
        logger.warning("pyaxmlparser not installed — APK autofill skipped")
        return {}

    try:
        if disk_path:
            return _meta_from_apk_path(disk_path)

        _rewind(upload)
        with tempfile.NamedTemporaryFile(suffix=".apk", delete=True) as tmp:
            for chunk in upload.chunks():
                tmp.write(chunk)
            tmp.flush()
            return _meta_from_apk_path(tmp.name)
    except Exception:
        logger.exception("Failed to parse APK metadata for autofill")
        return {}
    finally:
        if not disk_path:
            _rewind(upload)


def save_android_apk(
    request,
    restaurant: Restaurant,
    *,
    upload=None,
    apk_url: str | None = None,
    version: str | None = None,
    package_name: str | None = None,
    disk_path: str | None = None,
) -> Response:
    """
    Accept either a multipart APK file or an external URL (Play / CDN).
    On file upload, version + package are always auto-filled from the APK when
    pyaxmlparser can read the manifest. Explicit form values still win.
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
                {
                    "detail": (
                        f"APK must be {MAX_APK_BYTES // (1024 * 1024)} MB or smaller."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Always try to autofill version + package (works for 100MB+ builds).
        parsed = extract_apk_metadata(upload, disk_path=disk_path)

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

"""Helpers for platform audit logging."""

from __future__ import annotations

from .models import PlatformAuditLog, Restaurant


def client_ip(request) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR")


def log_platform_action(
    *,
    request,
    action: str,
    summary: str,
    restaurant: Restaurant | None = None,
    metadata: dict | None = None,
) -> PlatformAuditLog:
    return PlatformAuditLog.objects.create(
        actor=request.user if request.user.is_authenticated else None,
        restaurant=restaurant,
        action=action,
        summary=summary[:255],
        metadata=metadata or {},
        ip_address=client_ip(request),
    )

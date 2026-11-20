"""
Cancel active orders older than N hours (default 24).

  python manage.py cancel_stale_orders
  python manage.py cancel_stale_orders --hours 24 --dry-run
"""

from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta

from apps.orders.models import Order
from apps.orders.services import ACTIVE_STATUSES, cancel_stale_orders


class Command(BaseCommand):
    help = "Auto-cancel active orders older than the given age (default 24 hours)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--hours",
            type=int,
            default=24,
            help="Cancel orders with placed_at older than this many hours (default: 24).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="List matching orders without cancelling.",
        )

    def handle(self, *args, **options):
        hours = options["hours"]
        dry_run = options["dry_run"]
        cutoff = timezone.now() - timedelta(hours=hours)
        qs = Order.objects.filter(
            status__in=ACTIVE_STATUSES, placed_at__lt=cutoff
        ).order_by("placed_at")

        if dry_run:
            count = qs.count()
            self.stdout.write(
                self.style.WARNING(
                    f"Dry run: {count} order(s) would be cancelled (>{hours}h old)."
                )
            )
            for order in qs[:50]:
                age_h = (timezone.now() - order.placed_at).total_seconds() / 3600
                self.stdout.write(
                    f"  {order.order_number}  {order.status}  "
                    f"placed {order.placed_at.isoformat()}  (~{age_h:.1f}h)"
                )
            if count > 50:
                self.stdout.write(f"  … and {count - 50} more")
            return

        cancelled = cancel_stale_orders(older_than_hours=hours)
        self.stdout.write(
            self.style.SUCCESS(
                f"Cancelled {len(cancelled)} stale order(s) older than {hours}h."
            )
        )
        for order in cancelled:
            self.stdout.write(f"  {order.order_number}")

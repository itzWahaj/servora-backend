"""
Delete guest checkout customer accounts.

Guests use emails like:
  guest_03xxxxxxxxx@guest.local
  guest_03xxxxxxxxx@guest.foodieslounge.local

WARNING: Related orders, addresses, favorites, and memberships are deleted
via CASCADE.

  python manage.py purge_guest_customers --dry-run
  python manage.py purge_guest_customers --yes
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db.models import Q

User = get_user_model()


def guest_queryset():
    return User.objects.filter(role=User.Role.CUSTOMER).filter(
        Q(email__iendswith="@guest.local")
        | Q(email__iendswith="@guest.foodieslounge.local")
        | Q(email__istartswith="guest_")
    ).exclude(
        Q(role=User.Role.PLATFORM_ADMIN)
        | Q(is_superuser=True)
        | Q(is_staff=True)
    )


class Command(BaseCommand):
    help = "Remove guest checkout customer accounts (and cascaded orders)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="List guests that would be deleted without deleting.",
        )
        parser.add_argument(
            "--yes",
            action="store_true",
            help="Confirm deletion (required unless --dry-run).",
        )

    def handle(self, *args, **options):
        qs = guest_queryset().order_by("id")
        count = qs.count()
        self.stdout.write(f"Found {count} guest customer account(s).")

        if count == 0:
            return

        for user in qs[:50]:
            self.stdout.write(f"  • id={user.id}  {user.email}  phone={user.phone or '—'}")
        if count > 50:
            self.stdout.write(f"  … and {count - 50} more")

        if options["dry_run"]:
            self.stdout.write(self.style.WARNING("Dry run — nothing deleted."))
            return

        if not options["yes"]:
            self.stdout.write(
                self.style.ERROR("Refusing to delete without --yes (or use --dry-run).")
            )
            return

        deleted, breakdown = qs.delete()
        self.stdout.write(self.style.SUCCESS(f"Deleted {deleted} row(s)."))
        for model, n in sorted(breakdown.items(), key=lambda x: -x[1]):
            self.stdout.write(f"  {model}: {n}")

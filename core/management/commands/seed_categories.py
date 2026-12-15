from django.core.management.base import BaseCommand

from core.constants import DEFAULT_CATEGORIES
from core.models import Category


class Command(BaseCommand):
    help = "Create the default item categories. Safe to run many times (no duplicates)."

    def handle(self, *args, **options):
        created_count = 0
        for name, description in DEFAULT_CATEGORIES:
            # iexact: "books" bhi existing "Books" maana jaayega, duplicate nahi banega.
            if Category.objects.filter(name__iexact=name).exists():
                continue
            Category.objects.create(name=name, description=description)
            created_count += 1
        self.stdout.write(self.style.SUCCESS(
            f"{created_count} categor{'y' if created_count == 1 else 'ies'} created, "
            f"{len(DEFAULT_CATEGORIES) - created_count} already existed."
        ))

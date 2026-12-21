from django.core.management.base import BaseCommand

from core.views_misc import ensure_packages_seeded


class Command(BaseCommand):
    help = "Create the default membership packages if they are missing."

    def handle(self, *args, **options):
        ensure_packages_seeded()
        self.stdout.write(self.style.SUCCESS("Packages seeded."))

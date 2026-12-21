from django.core.management.base import BaseCommand

from core.models import User
from core.utils import expire_if_needed


class Command(BaseCommand):
    help = "Expire overdue packages and send renewal reminders."

    def handle(self, *args, **options):
        changed = 0
        for user in User.objects.filter(package__isnull=False):
            if expire_if_needed(user):
                changed += 1
        self.stdout.write(self.style.SUCCESS("Updated " + str(changed) + " user(s)."))

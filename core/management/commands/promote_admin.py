from django.core.management.base import BaseCommand, CommandError

from core.models import User
from core.services.admin_service import AdminActionError, promote_to_admin


class Command(BaseCommand):
    help = (
        "Give an EXISTING ReCircle account administrator access. "
        "Register the account normally first; this command never creates users or passwords."
    )

    def add_arguments(self, parser):
        parser.add_argument("username", help="Username of the existing account to promote.")

    def handle(self, *args, **options):
        try:
            user, changed = promote_to_admin(options["username"])
        except User.DoesNotExist as error:
            raise CommandError(str(error))
        except AdminActionError as error:
            raise CommandError(str(error))
        if changed:
            self.stdout.write(self.style.SUCCESS(f'"{user.username}" is now an administrator.'))
        else:
            self.stdout.write(f'"{user.username}" is already an administrator. Nothing changed.')

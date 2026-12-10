import os
from django.core.management.base import BaseCommand, CommandError
from identity.seed import create_server_admin, prompt_interactive_admin_creation
from identity.models import ServerAdmin


class Command(BaseCommand):
    help = "Create or update a Masar Server Super Admin account from the terminal"

    def add_arguments(self, parser):
        parser.add_argument(
            '--non-interactive',
            action='store_true',
            help='Create admin without prompting (requires --email and --password, or MASAR_ADMIN_EMAIL/MASAR_ADMIN_PASSWORD env vars)',
        )
        parser.add_argument('--email', type=str, default='', help='Administrator email address')
        parser.add_argument('--name', type=str, default='', help='Administrator full name')
        parser.add_argument('--password', type=str, default='', help='Administrator password (min 8 chars)')

    def handle(self, *args, **options):
        if options.get('non_interactive'):
            email = (options.get('email') or os.environ.get('MASAR_ADMIN_EMAIL', '')).strip()
            name = (options.get('name') or os.environ.get('MASAR_ADMIN_NAME', '')).strip()
            password = options.get('password') or os.environ.get('MASAR_ADMIN_PASSWORD', '')
            if not email or not password:
                raise CommandError(
                    "Non-interactive mode requires explicit --email and --password arguments "
                    "(or MASAR_ADMIN_EMAIL and MASAR_ADMIN_PASSWORD environment variables)."
                )
            try:
                admin = create_server_admin(admin_email=email, admin_name=name, admin_password=password)
            except ValueError as exc:
                raise CommandError(str(exc)) from exc
            self.stdout.write(
                self.style.SUCCESS(f"[✓] Server Super Admin configured: {admin.email} ({admin.full_name})")
            )
            return

        admins = ServerAdmin.objects.filter(is_server_admin=True)
        if admins.count() > 0:
            self.stdout.write(self.style.WARNING(f"Database contains {admins.count()} admin(s):"))
            for a in admins:
                self.stdout.write(f" - {a.email} ({a.full_name})")
            self.stdout.write("To add another admin or update credentials, enter details below:")
        prompt_interactive_admin_creation(force=True)

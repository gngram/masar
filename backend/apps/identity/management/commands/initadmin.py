"""Create or update a Masar Server Super Admin account from the terminal."""
import getpass
import os

from django.core.management.base import BaseCommand, CommandError

from backend.apps.identity.models import TenantUser
from backend.masar_core.managers.user_manager import UserManager


class Command(BaseCommand):
    help = 'Create or update a Masar Server Super Admin account from the terminal'

    def add_arguments(self, parser):
        parser.add_argument(
            '--non-interactive',
            action='store_true',
            help='Create admin without prompting (requires --email and --password, or MASAR_ADMIN_EMAIL/MASAR_ADMIN_PASSWORD)',
        )
        parser.add_argument('--email', type=str, default='', help='Administrator email address')
        parser.add_argument('--name', type=str, default='', help='Administrator full name')
        parser.add_argument('--password', type=str, default='', help='Administrator password (min 8 chars)')

    def _upsert_admin(self, email: str, name: str, password: str) -> TenantUser:
        clean_email = str(email or '').strip()
        if not clean_email:
            raise CommandError('Administrator email is required.')
        if len(str(password or '').strip()) < 8:
            raise CommandError('Administrator password must be at least 8 characters long.')
        admin, created = TenantUser.objects.get_or_create(
            email=clean_email,
            defaults={
                'full_name': (name or 'Server Admin').strip(),
                'role': 'SERVER_SUPER_ADMIN',
                'is_server_admin': True,
                'is_active': True,
            },
        )
        if name and name.strip():
            admin.full_name = name.strip()
        admin.role = 'SERVER_SUPER_ADMIN'
        admin.is_server_admin = True
        admin.is_active = True
        admin.set_password(password)
        admin.save()
        return admin

    def handle(self, *args, **options):
        if options.get('non_interactive'):
            email = (options.get('email') or os.environ.get(UserManager.DEFAULT_ADMIN_EMAIL_ENV, '')).strip()
            name = (options.get('name') or os.environ.get(UserManager.DEFAULT_ADMIN_NAME_ENV, '')).strip()
            password = options.get('password') or os.environ.get(UserManager.DEFAULT_ADMIN_PASSWORD_ENV, '')
            if not email or not password:
                raise CommandError(
                    'Non-interactive mode requires explicit --email and --password arguments '
                    '(or MASAR_ADMIN_EMAIL and MASAR_ADMIN_PASSWORD environment variables).'
                )
            admin = self._upsert_admin(email, name, password)
            self.stdout.write(
                self.style.SUCCESS(f'Server Super Admin configured: {admin.email} ({admin.full_name})')
            )
            return

        admins = TenantUser.objects.filter(is_server_admin=True)
        if admins.exists():
            self.stdout.write(self.style.WARNING(f'Database contains {admins.count()} admin(s):'))
            for a in admins:
                self.stdout.write(f' - {a.email} ({a.full_name})')

        email = input('Admin email: ').strip()
        name = input('Admin full name [Server Admin]: ').strip() or 'Server Admin'
        password = getpass.getpass('Admin password (min 8 chars): ')
        confirm = getpass.getpass('Confirm password: ')
        if password != confirm:
            raise CommandError('Passwords do not match.')
        admin = self._upsert_admin(email, name, password)
        self.stdout.write(self.style.SUCCESS(f'Server Super Admin configured: {admin.email} ({admin.full_name})'))

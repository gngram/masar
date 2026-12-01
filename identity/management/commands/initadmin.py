from django.core.management.base import BaseCommand
from identity.seed import prompt_interactive_admin_creation, seed_initial_data
from identity.models import ServerAdmin

class Command(BaseCommand):
    help = "Interactively create or bootstrap the Masar Server Super Admin account"

    def add_arguments(self, parser):
        parser.add_argument('--non-interactive', action='store_true', help='Seed default admin without prompting')

    def handle(self, *args, **options):
        if options.get('non_interactive') or options.get('non-interactive'):
            seed_initial_data()
            self.stdout.write(self.style.SUCCESS("[✓] Initialized default administrator and production unit."))
        else:
            admins = ServerAdmin.objects.filter(is_server_admin=True)
            if admins.count() > 0:
                self.stdout.write(self.style.WARNING(f"Database contains {admins.count()} admin(s):"))
                for a in admins:
                    self.stdout.write(f" - {a.email} ({a.full_name})")
                self.stdout.write("To add another admin or update credentials, enter details below:")
            prompt_interactive_admin_creation(force=True)
